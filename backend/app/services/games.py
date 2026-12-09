"""Match lifecycle for every registered game.

The engine (app.games) is the only source of rules and computer moves. This
module owns ownership checks, persistence, versions, idempotency, companion
reactions and statistics, and works with any engine whose matches have one human
seat (0) and one companion seat (1).

Integrity:
- Every change goes through the ORM version column (GameMatch.version), so an
  update based on a stale read changes nothing and is reported as a conflict.
- The user's move and the companion's reply are saved in one transaction.
- A repeated action_id (a retried move) or request_id (a repeated create or
  restart) returns the stored result instead of applying it again; unique keys
  stop concurrent duplicates.
- Statuses move only along TRANSITIONS. Completed and abandoned matches are final.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from random import Random
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.config import settings
from app.core.errors import AppError, ConflictError, NotFoundError, RateLimitedError
from app.core.logging import log_event
from app.core.pagination import PageParams
from app.db.models import GameMatch, GameMove, GameParticipant, User, utcnow
from app.games import GAMES, reactions
from app.games.base import GameEngine, IllegalMove, Played
from app.games.personalities import personality
from app.personas.registry import CHARACTERS, Character
from app.repositories import games as repository
from app.schemas.common import Page
from app.schemas.games import (ChatAllowance, CompanionRecord, DifficultyRecord, GameOut, LevelOut, MatchCreate,
                               MatchOut, MatchSummary, MoveIn, MoveOut, ParticipantOut, ReactionOut, RecordCounts,
                               RestartIn, StatsOut)
from app.services import eligibility

logger = logging.getLogger(__name__)

HUMAN, COMPANION = 0, 1
ACTIVE, PAUSED, COMPLETED, ABANDONED = "active", "paused", "completed", "abandoned"
UNFINISHED, FINISHED = (ACTIVE, PAUSED), (COMPLETED, ABANDONED)
TRANSITIONS = {ACTIVE: {PAUSED, COMPLETED, ABANDONED}, PAUSED: {ACTIVE, ABANDONED}, COMPLETED: set(), ABANDONED: set()}
DEFAULT_LEVEL = "medium"
EVENT_NOTES = {
    "companion_block": "you just blocked a line the user was about to complete",
    "companion_threat": "you can complete a line on your next turn",
    "interesting_move": "the user just set up two ways to win",
    "human_block": "the user just blocked your line",
}


def new_rng() -> Random:
    """Randomness for computer moves and reaction lines. Tests replace it with a seeded one."""
    return Random()


@dataclass
class MatchRecord:
    match: GameMatch
    seats: list[GameParticipant]
    moves: list[GameMove]

    @property
    def companion(self) -> str:
        return next(seat.companion for seat in self.seats if seat.kind == "companion")

    def marker(self, kind: str) -> str:
        return next(seat.marker for seat in self.seats if seat.kind == kind)


class MatchConflict(ConflictError):
    """409 carrying the latest match so the client can redraw without another request."""

    def __init__(self, detail: str, code: str, latest: MatchOut):
        super().__init__(detail, code=code, extra={"match": latest.model_dump(mode="json")})


def engine_for(key: str) -> GameEngine:
    try:
        return GAMES[key]
    except KeyError:
        raise NotFoundError("This game isn't available yet.") from None


def describe_game(engine: GameEngine) -> GameOut:
    return GameOut(key=engine.key, name=engine.name, player_counts=list(engine.player_counts),
                   levels=[LevelOut(key=level.key, label=level.label, description=level.description)
                           for level in engine.levels.values()],
                   default_level=DEFAULT_LEVEL if DEFAULT_LEVEL in engine.levels else next(iter(engine.levels)),
                   first_player=["human", "companion", "random"])


def ensure_level(engine: GameEngine, level: str) -> str:
    if level not in engine.levels:
        raise AppError("Choose one of the listed difficulty levels.", code="invalid_difficulty", status_code=422)
    return level


async def authorize(db: AsyncSession, user_id: str, companion: str) -> tuple[Character, User | None]:
    """The companion, if this account may play with it (the Partner 18+ rule applies)."""
    character = eligibility.find_character(companion)
    profile = await db.get(User, user_id)
    eligibility.ensure_eligible(character, profile)
    return character, profile


def language_of(profile: User | None) -> str:
    return (profile.preferred_language if profile else None) or "english"


def actor(seat: int | None) -> str | None:
    return None if seat is None else "human" if seat == HUMAN else "companion"


def as_utc(value: datetime | None) -> datetime | None:
    # SQLite returns naive datetimes; every stored value is UTC.
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


async def load(db: AsyncSession, user_id: str, match_id: str) -> MatchRecord:
    match = await repository.get_match(db, user_id, match_id)
    if match is None:
        # The same answer whether the match is missing or belongs to someone else.
        raise NotFoundError("Match not found.")
    seats = (await repository.participants(db, [match.id]))[match.id]
    return MatchRecord(match, seats, await repository.moves(db, match.id))


def to_view(record: MatchRecord, *, replayed: bool = False) -> MatchOut:
    match = record.match
    engine = GAMES[match.game]
    outcome = engine.outcome(match.state)
    seat = None if match.status in FINISHED else engine.seat_to_move(match.state)
    last = (match.commentary or {}).get("last")
    return MatchOut(
        id=match.id, game=match.game, companion=record.companion, companion_style=personality(record.companion).style,
        difficulty=match.difficulty, status=match.status, version=match.version,
        participants=[ParticipantOut(seat=item.seat, kind=item.kind, companion=item.companion, marker=item.marker)
                      for item in record.seats],
        position=engine.view(match.state), turn=actor(seat),
        legal_moves=engine.legal_moves(match.state) if match.status == ACTIVE and seat == HUMAN else [],
        outcome=match.outcome, winner=actor(outcome.winner),
        winning_cells=list(outcome.line) if outcome.line else None,
        moves=[MoveOut(seq=move.seq, actor=actor(move.seat), action=move.action, created_at=as_utc(move.created_at))
               for move in record.moves],
        reaction=ReactionOut(**last) if last else None,
        chat=ChatAllowance(enabled=settings.games_chat_enabled,
                           remaining=max(0, settings.games_chat_per_match - match.chat_turns)),
        previous_match_id=match.previous_match_id, created_at=as_utc(match.created_at),
        updated_at=as_utc(match.updated_at), completed_at=as_utc(match.completed_at), replayed=replayed,
    )


def summary(match: GameMatch, seats: list[GameParticipant]) -> MatchSummary:
    return MatchSummary(
        id=match.id, game=match.game, companion=next(seat.companion for seat in seats if seat.kind == "companion"),
        difficulty=match.difficulty, status=match.status, outcome=match.outcome,
        position=GAMES[match.game].view(match.state), created_at=as_utc(match.created_at),
        updated_at=as_utc(match.updated_at), completed_at=as_utc(match.completed_at),
    )


def conflict(record: MatchRecord) -> MatchConflict:
    return MatchConflict("This board changed since you last saw it. Here is the latest.", "version_conflict",
                         to_view(record))


def ensure_playable(record: MatchRecord, version: int) -> None:
    match = record.match
    if match.status == PAUSED:
        raise MatchConflict("This match is paused. Resume it to keep playing.", "match_paused", to_view(record))
    if match.status in FINISHED:
        raise MatchConflict("This match has ended.", "match_finished", to_view(record))
    if version != match.version:
        raise conflict(record)


def build_match(db: AsyncSession, user_id: str, engine: GameEngine, companion: str, difficulty: str, first: int,
                request_id: str, language: str, rng: Random, previous: MatchRecord | None = None) -> MatchRecord:
    """Add a new active match to the session (not yet committed)."""
    now = utcnow()
    state = engine.new_state(first)
    earlier = {"recent": list((previous.match.commentary or {}).get("recent", []))} if previous else {}
    _, commentary = reactions.react(companion, "rematch" if previous else "match_started", language, earlier, 1, rng)
    match = GameMatch(id=str(uuid4()), user_id=user_id, game=engine.key, difficulty=difficulty, status=ACTIVE,
                      outcome=None, state=state, commentary=commentary, request_id=request_id,
                      previous_match_id=previous.match.id if previous else None, chat_turns=0,
                      created_at=now, updated_at=now)
    seats = [GameParticipant(match_id=match.id, seat=HUMAN, kind="human", companion=None,
                             marker=engine.marker(state, HUMAN)),
             GameParticipant(match_id=match.id, seat=COMPANION, kind="companion", companion=companion,
                             marker=engine.marker(state, COMPANION))]
    db.add(match)
    db.add_all(seats)
    return MatchRecord(match, seats, [])


async def replay_request(db: AsyncSession, user_id: str, request_id: str) -> MatchOut | None:
    existing = await repository.get_by_request(db, user_id, request_id)
    return to_view(await load(db, user_id, existing.id), replayed=True) if existing else None


def first_seat(choice: str, rng: Random, previous_first: int | None = None) -> int:
    if choice == "human":
        return HUMAN
    if choice == "companion":
        return COMPANION
    if choice == "alternate" and previous_first in (HUMAN, COMPANION):
        return 1 - previous_first
    return rng.choice((HUMAN, COMPANION))


async def create_match(db: AsyncSession, user_id: str, body: MatchCreate) -> MatchOut:
    engine = engine_for(body.game)
    ensure_level(engine, body.difficulty)
    if replay := await replay_request(db, user_id, body.request_id):
        return replay
    character, profile = await authorize(db, user_id, body.companion)
    rng = new_rng()
    record = build_match(db, user_id, engine, character.key, body.difficulty, first_seat(body.first, rng),
                         body.request_id, language_of(profile), rng)
    try:
        await db.commit()
    except IntegrityError:
        # A concurrent request with the same request_id won.
        await db.rollback()
        if replay := await replay_request(db, user_id, body.request_id):
            return replay
        raise
    log_event(logger, "game_match_created", game=engine.key, difficulty=body.difficulty, companion=character.key)
    return to_view(record)


def companion_reply(engine: GameEngine, record: MatchRecord, state: dict, rng: Random) -> Played | None:
    if engine.outcome(state).finished or engine.seat_to_move(state) != COMPANION:
        return None
    move = engine.choose_move(state, COMPANION, record.match.difficulty, personality(record.companion).style, rng)
    return engine.play(state, COMPANION, move)


async def resolve_conflict(db: AsyncSession, user_id: str, match_id: str, action_id: str | None) -> MatchOut:
    """After a lost race: the stored result if this action was applied by the winner, else a conflict."""
    record = await load(db, user_id, match_id)
    if action_id and any(move.action_id == action_id for move in record.moves):
        return to_view(record, replayed=True)
    raise conflict(record)


async def save_moves(db: AsyncSession, record: MatchRecord, played: list[tuple[Played, str | None]],
                     language: str, rng: Random, action_id: str | None = None) -> MatchOut:
    match, engine = record.match, GAMES[record.match.game]
    # Read before committing: a rollback expires the ORM object.
    user_id, match_id = match.user_id, match.id
    state = played[-1][0].state
    outcome = engine.outcome(state)
    version = match.version + 1
    human = next((item for item, _ in played if item.seat == HUMAN), None)
    companion = next((item for item, _ in played if item.seat == COMPANION), None)
    event = reactions.move_event(human, companion, actor(outcome.winner), outcome.finished)
    _, commentary = reactions.react(record.companion, event, language, match.commentary or {}, version, rng)
    now = utcnow()
    match.state, match.commentary, match.updated_at = state, commentary, now
    if outcome.finished:
        match.status, match.completed_at = COMPLETED, now
        match.outcome = "draw" if outcome.winner is None else "win" if outcome.winner == HUMAN else "loss"
    seq = record.moves[-1].seq if record.moves else 0
    new_moves = [GameMove(match_id=match.id, seq=seq + index, seat=item.seat, action=engine.action_for(item.move),
                          action_id=key, created_at=now) for index, (item, key) in enumerate(played, start=1)]
    db.add_all(new_moves)
    try:
        await db.commit()
    except (StaleDataError, IntegrityError):
        await db.rollback()
        return await resolve_conflict(db, user_id, match_id, action_id)
    record.moves.extend(new_moves)
    if outcome.finished:
        log_event(logger, "game_match_completed", game=match.game, difficulty=match.difficulty,
                  outcome=match.outcome, moves=len(record.moves))
    return to_view(record)


async def play_move(db: AsyncSession, user_id: str, match_id: str, body: MoveIn) -> MatchOut:
    """Apply the user's move and, if the game goes on, the companion's reply, atomically."""
    record = await load(db, user_id, match_id)
    if any(move.action_id == body.action_id for move in record.moves):
        return to_view(record, replayed=True)
    _, profile = await authorize(db, user_id, record.companion)
    ensure_playable(record, body.version)
    engine = engine_for(record.match.game)
    try:
        human = engine.play(record.match.state, HUMAN, engine.parse_move(body.action.model_dump()))
    except IllegalMove as error:
        raise MatchConflict(error.detail, error.code, to_view(record)) from None
    rng = new_rng()
    reply = companion_reply(engine, record, human.state, rng)
    played = [(human, body.action_id)] + ([(reply, None)] if reply else [])
    return await save_moves(db, record, played, language_of(profile), rng, action_id=body.action_id)


async def companion_move(db: AsyncSession, user_id: str, match_id: str, version: int) -> MatchOut:
    """Let the companion move when it is its turn, such as when it opens the game."""
    record = await load(db, user_id, match_id)
    if version < record.match.version:
        # Already advanced, by an earlier attempt or another tab.
        return to_view(record, replayed=True)
    _, profile = await authorize(db, user_id, record.companion)
    ensure_playable(record, version)
    engine = engine_for(record.match.game)
    rng = new_rng()
    reply = companion_reply(engine, record, record.match.state, rng)
    if reply is None:
        raise MatchConflict("It's your turn.", "not_companion_turn", to_view(record))
    return await save_moves(db, record, [(reply, None)], language_of(profile), rng)


async def change_status(db: AsyncSession, user_id: str, match_id: str, target: str) -> MatchOut:
    """Pause, resume or abandon. Repeating a request that already took effect is harmless."""
    record = await load(db, user_id, match_id)
    match = record.match
    if match.status == target:
        return to_view(record, replayed=True)
    if target not in TRANSITIONS[match.status]:
        raise MatchConflict("This match has ended.", "match_finished", to_view(record))
    if target == ACTIVE:
        # Resuming continues play, so the companion must still be available to this account.
        _, profile = await authorize(db, user_id, record.companion)
    else:
        profile = await db.get(User, user_id)
    if target == ABANDONED:
        _, match.commentary = reactions.react(record.companion, "abandoned", language_of(profile),
                                              match.commentary or {}, match.version + 1, new_rng())
    match.status, match.updated_at = target, utcnow()
    try:
        await db.commit()
    except StaleDataError:
        await db.rollback()
        raise conflict(await load(db, user_id, match_id)) from None
    return to_view(record)


async def restart(db: AsyncSession, user_id: str, match_id: str, body: RestartIn) -> MatchOut:
    """Start a fresh match with the same companion. An unfinished old match is marked abandoned,
    so earlier results are never rewritten."""
    if replay := await replay_request(db, user_id, body.request_id):
        return replay
    old = await load(db, user_id, match_id)
    engine = engine_for(old.match.game)
    difficulty = ensure_level(engine, body.difficulty or old.match.difficulty)
    character, profile = await authorize(db, user_id, old.companion)
    rng = new_rng()
    first = first_seat(body.first, rng, old.match.state.get("first"))
    if old.match.status in UNFINISHED:
        old.match.status, old.match.updated_at = ABANDONED, utcnow()
    record = build_match(db, user_id, engine, character.key, difficulty, first, body.request_id,
                         language_of(profile), rng, previous=old)
    try:
        await db.commit()
    except (StaleDataError, IntegrityError):
        await db.rollback()
        if replay := await replay_request(db, user_id, body.request_id):
            return replay
        raise conflict(await load(db, user_id, match_id)) from None
    log_event(logger, "game_match_created", game=engine.key, difficulty=difficulty, companion=character.key,
              rematch=True)
    return to_view(record)


async def list_matches(db: AsyncSession, user_id: str, view: str, game: str | None,
                       params: PageParams) -> Page[MatchSummary]:
    """Saved matches (active or paused) or recent ones (completed or abandoned), newest first."""
    if game:
        engine_for(game)
    rows, next_cursor = await repository.page(db, user_id, UNFINISHED if view == "saved" else FINISHED, game, params)
    seats = await repository.participants(db, [row.id for row in rows])
    return Page[MatchSummary](items=[summary(row, seats[row.id]) for row in rows], next_cursor=next_cursor)


async def statistics(db: AsyncSession, user_id: str, game: str) -> StatsOut:
    """Results from completed matches only. Abandoned matches are counted separately, never as losses."""
    engine = engine_for(game)
    totals, companions, levels = RecordCounts(), {}, {}
    abandoned = in_progress = 0
    for difficulty, companion, status, outcome, count in await repository.result_counts(db, user_id, game):
        if status == ABANDONED:
            abandoned += count
            continue
        if status != COMPLETED:
            in_progress += count
            continue
        buckets = (totals, companions.setdefault(companion, CompanionRecord(companion=companion)),
                   levels.setdefault(difficulty, DifficultyRecord(difficulty=difficulty)))
        for bucket in buckets:
            bucket.played += count
            if outcome == "win":
                bucket.wins += count
            elif outcome == "loss":
                bucket.losses += count
            else:
                bucket.draws += count
    order = {key: index for index, key in enumerate(CHARACTERS)}
    by_companion = sorted(companions.values(), key=lambda item: (-item.played, order.get(item.companion, 99)))
    level_order = {key: index for index, key in enumerate(engine.levels)}
    by_difficulty = sorted(levels.values(), key=lambda item: level_order.get(item.difficulty, 99))
    return StatsOut(game=game, completed=totals.played, wins=totals.wins, losses=totals.losses, draws=totals.draws,
                    win_rate=round(totals.wins / totals.played, 4) if totals.played else None,
                    abandoned=abandoned, in_progress=in_progress, by_companion=by_companion,
                    by_difficulty=by_difficulty, favourite_companion=by_companion[0].companion if by_companion else None)


def game_context(record: MatchRecord, character: Character) -> str:
    """A short, read-only description of the match for optional companion chat. Built from
    stored game data only; it never includes anything the user typed."""
    match = record.match
    engine = GAMES[match.game]
    outcome = engine.outcome(match.state)
    seat = engine.seat_to_move(match.state)
    if match.status == COMPLETED:
        status = "finished, " + ("a draw" if outcome.winner is None else "the user won" if outcome.winner == HUMAN
                                 else "you won")
    elif match.status == ABANDONED:
        status = "ended early"
    elif match.status == PAUSED:
        status = "paused"
    else:
        status = "in progress, " + ("your turn" if seat == COMPANION else "the user's turn")
    moves = "; ".join(f"{'you' if move.seat == COMPANION else 'the user'} took "
                      f"{engine.describe_move(engine.parse_move(move.action))}" for move in record.moves[-4:])
    last = (match.commentary or {}).get("last") or {}
    parts = [f"Game: {engine.name} against the user, difficulty {engine.levels[match.difficulty].label}.",
             f"You are {character.name} and play {record.marker('companion')}; the user plays {record.marker('human')}.",
             engine.describe(match.state) + ".", f"Status: {status}.",
             f"Recent moves: {moves or 'none yet'}."]
    if note := EVENT_NOTES.get(last.get("event")):
        parts.append(f"Latest event: {note}.")
    return " ".join(parts)


async def reserve_chat_turn(db: AsyncSession, user_id: str, match_id: str) -> int:
    """Count a chat message against the match allowance and return how many remain afterwards."""
    limit = settings.games_chat_per_match
    used = await repository.reserve_chat_turn(db, user_id, match_id, limit)
    if used is None:
        await db.rollback()
        raise RateLimitedError(60, "You've used this match's chat messages. Start a new match to chat more.",
                               code="game_chat_limit")
    await db.commit()
    return max(0, limit - used)


async def release_chat_turn(db: AsyncSession, user_id: str, match_id: str) -> None:
    try:
        await repository.release_chat_turn(db, user_id, match_id)
        await db.commit()
    except Exception:
        await db.rollback()
        logger.warning("game_chat_release_failed", exc_info=True)
