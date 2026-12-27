"""Match lifecycle for every registered game.

The engine (app.games) is the only source of rules and computer moves. This
module owns ownership checks, persistence, versions, idempotency, companion
reactions and statistics. The user always has seat 0 and companions the seats
after it: one in Tic-Tac-Toe, up to three in Ludo.

Three shapes of turn. In Tic-Tac-Toe the user's move and the companion's reply are
one request. In a stepwise game (Ludo) the user's roll and token move are
separate requests, and companions advance through companion_move, at most
COMPANION_STEPS stored steps at a time. In a thinking game (Chess) the user's
move is saved by itself and companion_move has Stockfish look for the reply.
Nothing runs between requests, so a closed browser or a restarted server only
leaves the match waiting for the next request. Dice are rolled here, on the
server, and saved with the step that used them. In a timed game (Quiz Battle) moves
depend on the server's clock: the user's move is saved with anything it sets off,
and companion_move applies whatever has come due, such as a question whose time ran
out. A new timed match is chosen from the account's earlier ones, one at a time. In a talking
game (Truth or Dare) moves never call a model; the lines companions write for the moment come one
at a time from app.services.truth_or_dare.

Integrity:
- Every change goes through the ORM version column (GameMatch.version), so an
  update based on a stale read changes nothing and is reported as a conflict.
- Everything one request does (a move and its reply, or several companion steps)
  is saved in one transaction.
- A repeated action_id (a retried move) or request_id (a repeated create or
  restart) returns the stored result instead of applying it again; unique keys
  stop concurrent duplicates.
- While an engine thinks no transaction is open. Its move is saved only if the match
  is still exactly as it was when the thinking began; otherwise it is thrown away.
- Statuses move only along TRANSITIONS. Completed and abandoned matches are final.
"""
import asyncio
import logging
import time
import weakref
from collections.abc import Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from random import Random
from typing import NamedTuple
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.config import settings
from app.core.errors import AppError, ConflictError, NotFoundError, RateLimitedError
from app.core.logging import log_event
from app.core.pagination import PageParams
from app.db.models import GameMatch, GameMove, GameParticipant, User, utcnow
from app.games import GAMES, reactions
from app.games.base import (GameEngine, IllegalMove, Outcome, Played, TableEngine, TalkingEngine, ThinkingEngine,
                            TimedEngine, is_stepwise, is_talking, is_thinking, is_timed)
from app.games.ludo import dice
from app.games.personalities import style_for
from app.personas.registry import CHARACTERS, Character
from app.repositories import games as repository
from app.schemas.common import Page
from app.schemas.games import (ChatAllowance, CompanionRecord, DifficultyRecord, GameOut, LevelOut, MatchCreate,
                               MatchOut, MatchSummary, MoveIn, MoveOut, ParticipantOut, PgnOut, ReactionOut,
                               RecordCounts, RestartIn, StatsOut)
from app.services import eligibility, stockfish
from app.services.group_talk import Group, Line, Member

logger = logging.getLogger(__name__)

HUMAN, COMPANION = 0, 1
ACTIVE, PAUSED, COMPLETED, ABANDONED = "active", "paused", "completed", "abandoned"
UNFINISHED, FINISHED = (ACTIVE, PAUSED), (COMPLETED, ABANDONED)
TRANSITIONS = {ACTIVE: {PAUSED, COMPLETED, ABANDONED}, PAUSED: {ACTIVE, ABANDONED}, COMPLETED: set(), ABANDONED: set()}
DEFAULT_LEVEL = "medium"
MIXED = "mixed"             # stored difficulty when companions at one table differ
COMPANION_STEPS = 24        # most steps (rolls and token moves) one companion_move request plays
EVENT_NOTES = {
    "companion_block": "you just blocked a line the user was about to complete",
    "companion_threat": "you can complete a line on your next turn",
    "interesting_move": "the user just set up two ways to win",
    "human_block": "the user just blocked your line",
    "ludo_captured": "the user just captured one of your tokens",
    "ludo_capture_user": "you just captured one of the user's tokens",
    "ludo_token_home": "one of your tokens just got home",
    "ludo_user_home": "one of the user's tokens just got home",
    "ludo_user_finished": "the user just brought all four tokens home",
    "chess_took_queen": "you just captured the user's queen",
    "chess_lost_queen": "the user just captured your queen",
    "chess_check": "you just put the user in check",
    "chess_checked": "the user just put you in check",
    "chess_user_strong": "the user just found a strong move",
    "chess_user_slip": "the user's last move helped you",
    "chess_draw_declined": "the user just offered a draw and you said no",
    "chess_resigned": "the user just resigned",
    "quiz_user_only": "the user got the last question right and you didn't",
    "quiz_me_only": "you got the last question right and the user didn't",
    "quiz_streak": "the user has answered several questions in a row correctly",
    "quiz_user_lead": "the user just took the lead",
    "quiz_ahead": "you just took the lead",
    "quiz_comeback": "the user just caught up after being well behind",
}

# Engine searches under way, by match and version. A second tab waits for the first one's answer.
_searches: dict[tuple[str, int], asyncio.Task] = {}
# Timed-match setups under way, by account. See setting_up.
_setups: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()


def new_rng() -> Random:
    """Randomness for computer moves and reaction lines. Tests replace it with a seeded one."""
    return Random()


def roll_die() -> int:
    """The die for every seat at the table. Tests replace it with scripted rolls."""
    return dice.roll()


def now_ms() -> int:
    """The server's clock in epoch milliseconds, for games with deadlines. Tests replace it."""
    return time.time_ns() // 1_000_000


@dataclass
class MatchRecord:
    match: GameMatch
    seats: list[GameParticipant]
    moves: list[GameMove]

    @property
    def companions(self) -> dict[int, str]:
        return {seat.seat: seat.companion for seat in self.seats if seat.kind == "companion"}

    @property
    def companion(self) -> str:
        """The first companion, who speaks for the table when no one in particular should."""
        return next(iter(self.companions.values()))

    def marker(self, kind: str) -> str:
        return next(seat.marker for seat in self.seats if seat.kind == kind)


@dataclass(frozen=True)
class Opponent:
    companion: str
    level: str


class MatchConflict(ConflictError):
    """409 carrying the latest match so the client can redraw without another request."""

    def __init__(self, detail: str, code: str, latest: MatchOut):
        super().__init__(detail, code=code, extra={"match": latest.model_dump(mode="json")})


def engine_for(key: str) -> GameEngine:
    try:
        return GAMES[key]
    except KeyError:
        raise NotFoundError("This game isn't available yet.") from None


def talk_service(engine: GameEngine):
    """The service module behind a talking game. They build on this module, so they're imported late."""
    if engine.key == "would-you-rather":
        from app.services import would_you_rather as service
    elif engine.key == "love-talk":
        from app.services import love_talk as service
    elif engine.key == "20-questions":
        from app.services import twenty_questions as service
    else:
        from app.services import truth_or_dare as service
    return service


def chat_limit(engine: GameEngine) -> int:
    """Model requests a match may make: table talk messages, or a talking game's companion lines."""
    return talk_service(engine).match_limit() if is_talking(engine) else settings.games_chat_per_match


def describe_game(engine: GameEngine) -> GameOut:
    return GameOut(key=engine.key, name=engine.name, player_counts=list(engine.player_counts),
                   levels=[LevelOut(key=level.key, label=level.label, description=level.description)
                           for level in engine.levels.values()],
                   default_level=DEFAULT_LEVEL if DEFAULT_LEVEL in engine.levels else next(iter(engine.levels)),
                   first_player=["human", "companion", "random"], colours=list(getattr(engine, "colours", ())))


def ensure_ready(engine: GameEngine) -> None:
    """Refuse to start a game whose companions couldn't move."""
    if is_thinking(engine):
        stockfish.ensure_installed()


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


async def authorize_table(db: AsyncSession, user_id: str, companions: Iterable[str]) -> User | None:
    """The account's profile, once every companion at the table has been checked."""
    profile = None
    for companion in companions:
        _, profile = await authorize(db, user_id, companion)
    return profile


class Listener(NamedTuple):
    """How the account likes companions to speak to it."""

    language: str
    address: str


def listener_of(profile: User | None) -> Listener:
    return Listener((profile.preferred_language if profile else None) or "english",
                    (profile.hindi_address if profile else None) or "neutral")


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
    window = getattr(GAMES.get(match.game), "event_window", None)
    if window:
        return MatchRecord(match, seats, await repository.latest_moves(db, match.id, window))
    return MatchRecord(match, seats, await repository.moves(db, match.id))


def to_view(record: MatchRecord, *, replayed: bool = False) -> MatchOut:
    match = record.match
    engine = GAMES[match.game]
    outcome = engine.outcome(match.state)
    seat = None if match.status in FINISHED else engine.seat_to_move(match.state)
    last = (match.commentary or {}).get("last")
    return MatchOut(
        id=match.id, game=match.game, companion=record.companion,
        companion_style=style_for(record.companion, match.game),
        difficulty=match.difficulty, status=match.status, version=match.version,
        participants=[ParticipantOut(seat=item.seat, kind=item.kind, companion=item.companion, marker=item.marker)
                      for item in record.seats],
        position=engine.view_at(match.state, now_ms()) if (is_timed(engine) or is_talking(engine))
        and match.status == ACTIVE else engine.view(match.state), turn=actor(seat),
        legal_moves=engine.legal_moves(match.state) if match.status == ACTIVE and seat == HUMAN else [],
        outcome=match.outcome, winner=actor(outcome.winner),
        winning_cells=list(outcome.line) if outcome.line else None,
        moves=[MoveOut(seq=move.seq, actor=actor(move.seat), seat=move.seat, action=move.action,
                       created_at=as_utc(move.created_at)) for move in record.moves],
        reaction=ReactionOut(**last) if last else None,
        chat=ChatAllowance(enabled=settings.games_chat_enabled,
                           remaining=max(0, chat_limit(engine) - match.chat_turns)),
        previous_match_id=match.previous_match_id, created_at=as_utc(match.created_at),
        updated_at=as_utc(match.updated_at), completed_at=as_utc(match.completed_at), replayed=replayed,
    )


def summary(match: GameMatch, seats: list[GameParticipant]) -> MatchSummary:
    companions = [seat.companion for seat in seats if seat.kind == "companion"]
    engine = GAMES[match.game]
    position = (engine.preview(match.state) if is_thinking(engine) or is_timed(engine) or is_talking(engine)
                else engine.view(match.state))
    return MatchSummary(
        id=match.id, game=match.game, companion=companions[0], companions=companions,
        difficulty=match.difficulty, status=match.status, outcome=match.outcome,
        position=position, created_at=as_utc(match.created_at),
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


def seat_opponents(engine: GameEngine, choices: list[tuple[str, str]]) -> list[Opponent]:
    """Check the table's size, the levels and that nobody is seated twice. `choices` are (companion, level)."""
    if len(choices) + 1 not in engine.player_counts:
        raise AppError("This game can't be played with that many companions.", code="invalid_players", status_code=422)
    table = [Opponent(eligibility.find_character(companion).key, ensure_level(engine, level))
             for companion, level in choices]
    if len({opponent.companion for opponent in table}) != len(table):
        raise AppError("Choose a different companion for each seat.", code="duplicate_companion", status_code=422)
    return table


def ensure_colour(engine: GameEngine, colour: str | None) -> str | None:
    if colour is not None and colour not in getattr(engine, "colours", ()):
        raise AppError("Choose one of the listed colours.", code="invalid_colour", status_code=422)
    return colour


def build_match(db: AsyncSession, user_id: str, engine: GameEngine, table: list[Opponent], first: int,
                request_id: str, listener: Listener, rng: Random, colour: str | None = None,
                previous: MatchRecord | None = None, state: dict | None = None) -> MatchRecord:
    """Add a new active match to the session (not yet committed). Timed games pass their `state`."""
    now = utcnow()
    levels = [opponent.level for opponent in table]
    if state is None and is_stepwise(engine):
        state = engine.start(first, colour=colour or engine.colours[0], levels=(None, *levels))
    elif state is None:
        state = engine.new_state(first)
    difficulty = levels[0] if len(set(levels)) == 1 else MIXED
    earlier = {"recent": list((previous.match.commentary or {}).get("recent", []))} if previous else {}
    commentary = speak(table[0].companion, "rematch" if previous else "match_started", listener, earlier, 1, rng)
    match = GameMatch(id=str(uuid4()), user_id=user_id, game=engine.key, difficulty=difficulty, status=ACTIVE,
                      outcome=None, state=state, commentary=commentary, request_id=request_id,
                      previous_match_id=previous.match.id if previous else None, chat_turns=0,
                      created_at=now, updated_at=now)
    seats = [GameParticipant(match_id=match.id, seat=HUMAN, kind="human", companion=None,
                             marker=engine.marker(state, HUMAN)),
             *(GameParticipant(match_id=match.id, seat=seat, kind="companion", companion=opponent.companion,
                               marker=engine.marker(state, seat))
               for seat, opponent in enumerate(table, start=COMPANION))]
    db.add(match)
    db.add_all(seats)
    return MatchRecord(match, seats, [])


async def replay_request(db: AsyncSession, user_id: str, request_id: str) -> MatchOut | None:
    existing = await repository.get_by_request(db, user_id, request_id)
    return to_view(await load(db, user_id, existing.id), replayed=True) if existing else None


def first_seat(choice: str, rng: Random, previous_first: int | None = None, seats: int = 2) -> int:
    if choice == "human":
        return HUMAN
    if choice == "companion":
        return COMPANION
    if choice == "alternate" and previous_first in range(seats):
        return (previous_first + 1) % seats
    return rng.choice(range(seats))


@asynccontextmanager
async def setting_up(db: AsyncSession, user_id: str, engine: GameEngine):
    """For timed games, one new match at a time per account until the transaction ends, so two tabs
    can't pick the same questions. Other games need no lock."""
    if not is_timed(engine):
        yield
        return
    lock = _setups.setdefault(user_id, asyncio.Lock())
    async with lock:
        if db.get_bind().dialect.name == "postgresql":
            # The same, across server processes. Released when the transaction commits or rolls back.
            await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"game-setup:{user_id}"})
        yield


async def timed_setup(db: AsyncSession, user_id: str, engine: TimedEngine, options: dict, table: list[Opponent],
                      rng: Random, language: str, replacing: str | None = None) -> dict:
    """A new timed match's state, chosen from the account's earlier matches of the game and shown in the
    content language for `language`, the account's saved preference. The match `replacing` is about to
    end, so it counts as ended. Call inside setting_up."""
    matches = [(ABANDONED if match_id == replacing else status, state)
               for match_id, status, state in await repository.game_states(db, user_id, engine.key)]
    try:
        return engine.setup(matches, options, [opponent.companion for opponent in table], rng, language)
    except IllegalMove as error:
        status = 409 if error.code == "not_enough_questions" else 422
        raise AppError(error.detail, code=error.code, status_code=status) from None


async def create_match(db: AsyncSession, user_id: str, body: MatchCreate) -> MatchOut:
    engine = engine_for(body.game)
    ensure_level(engine, body.difficulty)
    if body.quiz is not None and not is_timed(engine):
        raise AppError("Quiz settings are only for Quiz Battle.", code="invalid_setup", status_code=422)
    if body.would_you_rather is not None and engine.key != "would-you-rather":
        raise AppError("These settings are only for Would You Rather.", code="invalid_setup", status_code=422)
    if body.twenty_questions is not None and engine.key != "20-questions":
        raise AppError("These settings are only for 20 Questions.", code="invalid_setup", status_code=422)
    if body.love_talk is not None and engine.key != "love-talk":
        raise AppError("These settings are only for Love Talk.", code="invalid_setup", status_code=422)
    if replay := await replay_request(db, user_id, body.request_id):
        return replay
    ensure_ready(engine)
    choices = ([(body.companion, body.difficulty)] if body.opponents is None else
               [(opponent.companion, opponent.difficulty or body.difficulty) for opponent in body.opponents])
    table, colour = seat_opponents(engine, choices), ensure_colour(engine, body.colour)
    profile = await authorize_table(db, user_id, [opponent.companion for opponent in table])
    rng = new_rng()
    options = (body.quiz.model_dump() if body.quiz else
               body.would_you_rather.model_dump() if body.would_you_rather else
               body.twenty_questions.model_dump() if body.twenty_questions else
               body.love_talk.model_dump() if body.love_talk else {})
    if is_talking(engine) and (check := getattr(talk_service(engine), "check_table", None)):
        check([opponent.companion for opponent in table], options, profile)
    if is_talking(engine) and (prepare := getattr(talk_service(engine), "prepare", None)):
        # Server-side setup a game needs before it begins, such as its draw and the account's history.
        options = await prepare(db, user_id, engine, [opponent.companion for opponent in table], options, profile)
    async with setting_up(db, user_id, engine):
        state = (await timed_setup(db, user_id, engine, options, table, rng, listener_of(profile).language)
                 if is_timed(engine) else None)
        if is_talking(engine):
            state = begin(engine, [opponent.companion for opponent in table], listener_of(profile).language, options)
        record = build_match(db, user_id, engine, table, first_seat(body.first, rng, seats=len(table) + 1),
                             body.request_id, listener_of(profile), rng, colour, state=state)
        try:
            await db.commit()
        except IntegrityError:
            # A concurrent request with the same request_id won.
            await db.rollback()
            if replay := await replay_request(db, user_id, body.request_id):
                return replay
            raise
    log_event(logger, "game_match_created", game=engine.key, difficulty=record.match.difficulty,
              companion=record.companion, companions=len(table))
    return to_view(record)


def begin(engine: TalkingEngine, companions: list[str], language: str, options: dict) -> dict:
    """A talking game's first state. A setup its rules refuse is the client's to fix."""
    try:
        return engine.begin(companions, language, now_ms(), options)
    except IllegalMove as error:
        raise AppError(error.detail, code=error.code, status_code=422) from None


def companion_reply(engine: GameEngine, record: MatchRecord, state: dict, rng: Random) -> Played | None:
    if engine.outcome(state).finished or engine.seat_to_move(state) != COMPANION:
        return None
    move = engine.choose_move(state, COMPANION, record.match.difficulty, style_for(record.companion, engine.key), rng)
    return engine.play(state, COMPANION, move)


def advance_companions(engine: TableEngine, record: MatchRecord, rng: Random) -> list[Played]:
    """Play companions' rolls and token moves until it is the user's turn, the match ends,
    or COMPANION_STEPS is reached. Each step starts from the state the one before it left."""
    state, steps, companions = record.match.state, [], record.companions
    while len(steps) < COMPANION_STEPS and (seat := engine.seat_to_move(state)) in companions:
        chosen = engine.choose_move(state, seat, engine.level_for(state, seat),
                                    style_for(companions[seat], engine.key), rng)
        steps.append(engine.play(state, seat, engine.with_chance(state, seat, chosen, roll_die)))
        state = steps[-1].state
    return steps


def speak(character: str, event: str | None, listener: Listener, commentary: dict, version: int, rng: Random,
          seq: int | None = None) -> dict:
    """The match's commentary after `character` reacts to `event`, if they do. `seq` is the move it's about."""
    reaction, commentary = reactions.react(character, event, listener.language, commentary, version, rng,
                                           listener.address)
    if reaction:
        commentary["last"]["companion"] = character
        if seq is not None:
            commentary["last"]["seq"] = seq
    return commentary


def last_seq(record: MatchRecord) -> int:
    return record.moves[-1].seq if record.moves else 0


def comment(record: MatchRecord, steps: list[Played], outcome: Outcome, listener: Listener, version: int,
            rng: Random) -> dict:
    """The match's commentary after these steps, with at most one new reaction."""
    commentary = record.match.commentary or {}
    engine = GAMES[record.match.game]
    if is_talking(engine):
        return commentary   # the conversation is the game: no template reactions
    if is_stepwise(engine) or is_thinking(engine) or is_timed(engine):
        speaker, event, index = engine.reaction(steps, record.companions, outcome, commentary, version, rng)
        seq = None if index is None else last_seq(record) + 1 + index
        return speak(speaker or record.companion, event, listener, commentary, version, rng, seq)
    human = next((step for step in steps if step.seat == HUMAN), None)
    companion = next((step for step in steps if step.seat == COMPANION), None)
    event = reactions.move_event(human, companion, actor(outcome.winner), outcome.finished)
    return speak(record.companion, event, listener, commentary, version, rng)


async def resolve_conflict(db: AsyncSession, user_id: str, match_id: str, action_id: str | None) -> MatchOut:
    """After a lost race: the stored result if this action was applied by the winner, else a conflict."""
    record = await load(db, user_id, match_id)
    if action_id and any(move.action_id == action_id for move in record.moves):
        return to_view(record, replayed=True)
    raise conflict(record)


async def save_moves(db: AsyncSession, record: MatchRecord, played: list[tuple[Played, str | None]],
                     listener: Listener, rng: Random, action_id: str | None = None) -> MatchOut:
    match, engine = record.match, GAMES[record.match.game]
    # Read before committing: a rollback expires the ORM object.
    user_id, match_id = match.user_id, match.id
    state = played[-1][0].state
    outcome = engine.outcome(state)
    version = match.version + 1
    commentary = comment(record, [item for item, _ in played], outcome, listener, version, rng)
    now = utcnow()
    match.state, match.commentary, match.updated_at = state, commentary, now
    if outcome.finished:
        match.status, match.completed_at = COMPLETED, now
        if is_timed(engine):
            # Shared first place is a draw only for those sharing it.
            match.outcome = engine.result(state)
        elif is_talking(engine):
            # Most have no winner. One that does (20 Questions) says how the user came out.
            match.outcome = engine.result(state) if hasattr(engine, "result") else None
        else:
            match.outcome = "draw" if outcome.winner is None else "win" if outcome.winner == HUMAN else "loss"
    seq = last_seq(record)
    new_moves = [GameMove(match_id=match.id, seq=seq + index, seat=item.seat,
                          action=item.event or engine.action_for(item.move), action_id=key, created_at=now)
                 for index, (item, key) in enumerate(played, start=1)]
    db.add_all(new_moves)
    try:
        await db.commit()
    except (StaleDataError, IntegrityError):
        await db.rollback()
        return await resolve_conflict(db, user_id, match_id, action_id)
    record.moves.extend(new_moves)
    if outcome.finished:
        log_event(logger, "game_match_completed", game=match.game, difficulty=match.difficulty,
                  outcome=match.outcome, moves=record.moves[-1].seq)
    return to_view(record)


async def play_move(db: AsyncSession, user_id: str, match_id: str, body: MoveIn) -> MatchOut:
    """Apply the user's move. In games like Tic-Tac-Toe the companion's reply is applied with it."""
    record = await load(db, user_id, match_id)
    if any(move.action_id == body.action_id for move in record.moves):
        return to_view(record, replayed=True)
    profile = await authorize_table(db, user_id, record.companions.values())
    ensure_playable(record, body.version)
    engine = engine_for(record.match.game)
    try:
        move = engine.parse_move(body.action.model_dump())
    except IllegalMove as error:
        # A move that belongs to a different game.
        raise AppError(error.detail, code=error.code, status_code=422) from None
    if is_timed(engine):
        return await play_timed(db, record, engine, move, body.action_id, listener_of(profile))
    if is_talking(engine):
        return await talk_service(engine).play(db, user_id, record, engine, move, body.action_id, profile)
    try:
        if is_stepwise(engine):
            move = engine.with_chance(record.match.state, HUMAN, move, roll_die)
        human = engine.play(record.match.state, HUMAN, move)
    except IllegalMove as error:
        raise MatchConflict(error.detail, error.code, to_view(record)) from None
    rng = new_rng()
    replies_now = not is_stepwise(engine) and not is_thinking(engine)
    reply = companion_reply(engine, record, human.state, rng) if replies_now else None
    played = [(human, body.action_id)] + ([(reply, None)] if reply else [])
    return await save_moves(db, record, played, listener_of(profile), rng, action_id=body.action_id)


async def play_timed(db: AsyncSession, record: MatchRecord, engine: TimedEngine, move: object, action_id: str,
                     listener: Listener) -> MatchOut:
    """The user's move in a game against the clock, saved with anything it sets off. If time ran
    out first, what came due is saved and the move is refused with the match as it now stands."""
    now, rng = now_ms(), new_rng()
    try:
        steps = engine.play_at(record.match.state, move, now, rng)
    except IllegalMove as error:
        due = engine.settle(record.match.state, now)
        latest = await save_moves(db, record, [(step, None) for step in due], listener, rng) if due else to_view(record)
        raise MatchConflict(error.detail, error.code, latest) from None
    played = [(steps[0], action_id), *((step, None) for step in steps[1:])]
    return await save_moves(db, record, played, listener, rng, action_id=action_id)


async def settle_timed(db: AsyncSession, user_id: str, record: MatchRecord, engine: TimedEngine,
                       listener: Listener) -> MatchOut:
    """Apply whatever the clock has made due, such as a question whose time ran out. With nothing
    due, the match is returned unchanged; its view says when to ask again."""
    steps = engine.settle(record.match.state, now_ms())
    if not steps:
        return to_view(record, replayed=True)
    match_id = record.match.id
    try:
        return await save_moves(db, record, [(step, None) for step in steps], listener, new_rng())
    except MatchConflict:
        # Another tab or request got there first.
        return to_view(await load(db, user_id, match_id), replayed=True)


async def companion_move(db: AsyncSession, user_id: str, match_id: str, version: int) -> MatchOut:
    """Let companions play when it is their turn: an opening move, a chess reply, or Ludo turns until
    the user's. In a quiz, close a question whose time is up.

    The request only asks for progress. Dice and moves are chosen here, and a repeat
    with an older version returns the match without playing anything."""
    record = await load(db, user_id, match_id)
    if version < record.match.version:
        # Already advanced, by an earlier attempt or another tab.
        return to_view(record, replayed=True)
    profile = await authorize_table(db, user_id, record.companions.values())
    ensure_playable(record, version)
    engine = engine_for(record.match.game)
    if is_talking(engine):
        raise MatchConflict("Companions speak through the game's conversation.", "not_companion_turn", to_view(record))
    if is_thinking(engine):
        return await think_and_move(db, user_id, record, listener_of(profile))
    if is_timed(engine):
        return await settle_timed(db, user_id, record, engine, listener_of(profile))
    rng = new_rng()
    if is_stepwise(engine):
        steps = advance_companions(engine, record, rng)
    else:
        reply = companion_reply(engine, record, record.match.state, rng)
        steps = [reply] if reply else []
    if not steps:
        raise MatchConflict("It's your turn.", "not_companion_turn", to_view(record))
    return await save_moves(db, record, [(step, None) for step in steps], listener_of(profile), rng)


async def find_move(engine: ThinkingEngine, state: dict, level: str, style: str, seed: str) -> object:
    """The companion's move. The same position and seed give the same move, so trying again is safe."""
    wanted = engine.search_for(state, COMPANION, level)
    candidates = await stockfish.pool.search(wanted) if wanted else []
    try:
        return engine.choose(state, COMPANION, level, style, candidates, Random(seed))
    except IllegalMove:
        logger.error("game_engine_no_move", extra={"game": engine.key})
        raise stockfish.EngineUnavailable from None


async def think_and_move(db: AsyncSession, user_id: str, record: MatchRecord, listener: Listener) -> MatchOut:
    """Have the engine look for the companion's move, then save it if nothing has changed meanwhile."""
    match, engine = record.match, GAMES[record.match.game]
    if engine.seat_to_move(match.state) != COMPANION:
        raise MatchConflict("It's your turn.", "not_companion_turn", to_view(record))
    match_id, version = key = match.id, match.version
    search = _searches.get(key)
    if search is None:
        search = _searches[key] = asyncio.create_task(
            find_move(engine, match.state, match.difficulty, style_for(record.companion, engine.key),
                      f"{match_id}:{version}"))
        search.add_done_callback(lambda _: _searches.pop(key, None))
    # Ends the transaction, so nothing is held open while the engine thinks.
    await db.rollback()
    move = await asyncio.shield(search)
    record = await load(db, user_id, match_id)
    if record.match.version != version or record.match.status != ACTIVE:
        # Paused, resigned, or played from another tab meanwhile.
        return to_view(record, replayed=True)
    try:
        return await save_moves(db, record, [(engine.play(record.match.state, COMPANION, move), None)], listener,
                                new_rng())
    except MatchConflict:
        return to_view(await load(db, user_id, match_id), replayed=True)


async def change_status(db: AsyncSession, user_id: str, match_id: str, target: str) -> MatchOut:
    """Pause, resume or abandon. Repeating a request that already took effect is harmless."""
    record = await load(db, user_id, match_id)
    match = record.match
    if match.status == target:
        return to_view(record, replayed=True)
    if target not in TRANSITIONS[match.status]:
        raise MatchConflict("This match has ended.", "match_finished", to_view(record))
    engine = GAMES[match.game]
    if target == PAUSED and is_timed(engine) and not engine.can_pause(match.state):
        raise MatchConflict("Finish this question before pausing.", "question_open", to_view(record))
    if target == ACTIVE:
        # Resuming continues play, so every companion must still be available to this account.
        profile = await authorize_table(db, user_id, record.companions.values())
    else:
        profile = await db.get(User, user_id)
    if target == ABANDONED:
        match.commentary = speak(record.companion, "abandoned", listener_of(profile), match.commentary or {},
                                 match.version + 1, new_rng())
        if is_talking(engine):
            match.state = engine.erase(match.state)
    match.status, match.updated_at = target, utcnow()
    try:
        await db.commit()
    except StaleDataError:
        await db.rollback()
        raise conflict(await load(db, user_id, match_id)) from None
    return to_view(record)


async def talk(db: AsyncSession, user_id: str, match_id: str, version: int, write) -> MatchOut:
    """POST /speak: whatever a talking game's companions owe it next, written through `write`."""
    match = await repository.get_match(db, user_id, match_id)
    if match is None:
        raise NotFoundError("Match not found.")
    return await talk_service(engine_for(match.game)).speak_next(db, user_id, match_id, version, write)


async def delete_match(db: AsyncSession, user_id: str, match_id: str) -> None:
    """Remove a match for good, whatever its status. It leaves history and statistics."""
    if not await repository.delete_match(db, user_id, match_id):
        raise NotFoundError("Match not found.")
    await db.commit()
    log_event(logger, "game_match_deleted")


async def restart(db: AsyncSession, user_id: str, match_id: str, body: RestartIn) -> MatchOut:
    """Start a fresh match with the same companions, levels and colours. An unfinished old match is
    marked abandoned, so earlier results are never rewritten."""
    if replay := await replay_request(db, user_id, body.request_id):
        return replay
    old = await load(db, user_id, match_id)
    engine = engine_for(old.match.game)
    ensure_ready(engine)
    old_level = engine.level_for if is_stepwise(engine) else lambda _state, _seat: old.match.difficulty
    table = seat_opponents(engine, [(companion, body.difficulty or old_level(old.match.state, seat))
                                    for seat, companion in old.companions.items()])
    profile = await authorize_table(db, user_id, old.companions.values())
    rng = new_rng()
    first = first_seat(body.first, rng, old.match.state.get("first"), len(old.seats))
    options = engine.options_of(old.match.state) if is_talking(engine) else {}
    if is_talking(engine) and (prepare := getattr(talk_service(engine), "prepare", None)):
        options = await prepare(db, user_id, engine, list(old.companions.values()), options, profile)
    async with setting_up(db, user_id, engine):
        # Read before the old match changes, so the query doesn't write that change early.
        state = (await timed_setup(db, user_id, engine, engine.options_of(old.match.state), table, rng,
                                   listener_of(profile).language, replacing=old.match.id) if is_timed(engine) else None)
        if is_talking(engine):
            state = begin(engine, list(old.companions.values()), listener_of(profile).language, options)
        if old.match.status in UNFINISHED:
            old.match.status, old.match.updated_at = ABANDONED, utcnow()
            if is_talking(engine):
                old.match.state = engine.erase(old.match.state)
        record = build_match(db, user_id, engine, table, first, body.request_id, listener_of(profile), rng,
                             old.marker("human") if is_stepwise(engine) else None, previous=old, state=state)
        try:
            await db.commit()
        except (StaleDataError, IntegrityError):
            await db.rollback()
            if replay := await replay_request(db, user_id, body.request_id):
                return replay
            raise conflict(await load(db, user_id, match_id)) from None
    log_event(logger, "game_match_created", game=engine.key, difficulty=record.match.difficulty,
              companion=record.companion, companions=len(table), rematch=True)
    return to_view(record)


async def list_matches(db: AsyncSession, user_id: str, view: str, game: str | None,
                       params: PageParams) -> Page[MatchSummary]:
    """Saved matches (active or paused) or recent ones (completed or abandoned), newest first."""
    if game:
        engine_for(game)
    rows, next_cursor = await repository.page(db, user_id, UNFINISHED if view == "saved" else FINISHED, game, params)
    seats = await repository.participants(db, [row.id for row in rows])
    return Page[MatchSummary](items=[summary(row, seats[row.id]) for row in rows], next_cursor=next_cursor)


async def read_pgn(db: AsyncSession, user_id: str, match_id: str) -> PgnOut:
    """A chess match as a PGN file, finished or not."""
    record = await load(db, user_id, match_id)
    match, engine = record.match, GAMES[record.match.game]
    if not hasattr(engine, "pgn"):
        raise NotFoundError("This game can't be saved as a PGN file.")
    profile = await db.get(User, user_id)
    names = {HUMAN: (profile.name if profile else "") or "You",
             **{seat: CHARACTERS[key].name for seat, key in record.companions.items()}}
    day = as_utc(match.created_at).date()
    return PgnOut(filename=f"joyside-ai-chess-{day}.pgn", pgn=engine.pgn(match.state, names, day))


def add_result(bucket: RecordCounts, outcome: str | None, count: int) -> None:
    bucket.played += count
    if outcome == "win":
        bucket.wins += count
    elif outcome == "loss":
        bucket.losses += count
    elif outcome == "draw":
        bucket.draws += count
    # A game nobody wins (Truth or Dare) is only played.


async def statistics(db: AsyncSession, user_id: str, game: str) -> StatsOut:
    """Results from completed matches only. Abandoned matches are counted separately, never as losses.
    In games that rank everyone, first place is a win and any other place a loss."""
    engine = engine_for(game)
    totals, companions, levels = RecordCounts(), {}, {}
    abandoned = in_progress = 0
    for difficulty, status, outcome, count in await repository.match_counts(db, user_id, game):
        if status == ABANDONED:
            abandoned += count
        elif status != COMPLETED:
            in_progress += count
        else:
            add_result(totals, outcome, count)
            add_result(levels.setdefault(difficulty, DifficultyRecord(difficulty=difficulty)), outcome, count)
    for companion, status, outcome, count in await repository.companion_counts(db, user_id, game):
        if status == COMPLETED:
            add_result(companions.setdefault(companion, CompanionRecord(companion=companion)), outcome, count)
    order = {key: index for index, key in enumerate(CHARACTERS)}
    by_companion = sorted(companions.values(), key=lambda item: (-item.played, order.get(item.companion, 99)))
    level_order = {key: index for index, key in enumerate(engine.levels)}
    by_difficulty = sorted(levels.values(), key=lambda item: level_order.get(item.difficulty, 99))
    return StatsOut(game=game, completed=totals.played, wins=totals.wins, losses=totals.losses, draws=totals.draws,
                    win_rate=round(totals.wins / totals.played, 4) if totals.played else None,
                    abandoned=abandoned, in_progress=in_progress, by_companion=by_companion,
                    by_difficulty=by_difficulty, favourite_companion=by_companion[0].companion if by_companion else None)


def table_group(record: MatchRecord, profile: User | None, lines: Iterable[Line] = ()) -> Group:
    """Who is at the table, from the saved match, and what they've said."""
    # Quiz seats have a colour on screen but nothing to play with it.
    timed = is_timed(GAMES[record.match.game])
    marks = {seat.seat: "" if timed else f"plays {seat.marker}" for seat in record.seats}
    members = (CHARACTERS[key] for key in record.companions.values())
    return Group(activity=f"a game of {GAMES[record.match.game].name}", lines=tuple(lines),
                 members=tuple(Member(character.key, character.name, character.role, marks[seat])
                               for seat, character in zip(record.companions, members, strict=True)),
                 user_name=(profile.name if profile else "") or "", user_note=marks[HUMAN])


def game_context(record: MatchRecord, character: Character) -> str:
    """A short, read-only description of the match for optional companion chat. Built from
    stored game data only; it never includes anything the user typed."""
    match = record.match
    engine = GAMES[match.game]
    outcome = engine.outcome(match.state)
    turn = engine.seat_to_move(match.state)
    mine = next(seat for seat, key in record.companions.items() if key == character.key)
    others = {seat: CHARACTERS[key].name for seat, key in record.companions.items() if seat != mine}

    def who(seat: int) -> str:
        return "you" if seat == mine else "the user" if seat == HUMAN else others[seat]

    if match.status == COMPLETED:
        status = "finished, " + ("a draw" if outcome.winner is None else f"{who(outcome.winner)} won")
    elif match.status == ABANDONED:
        status = "ended early"
    elif match.status == PAUSED:
        status = "paused"
    elif is_timed(engine):
        status = "in progress"
    else:
        status = "in progress, " + ("your turn" if turn == mine else f"{who(turn)}'s turn")
    last = (match.commentary or {}).get("last") or {}
    note = EVENT_NOTES.get(last.get("event"))
    latest = f"Latest event: {note}." if note and last.get("companion", character.key) == character.key else ""
    if is_timed(engine):
        rivals = " and ".join(["the user", *others.values()])
        names = {seat.seat: who(seat.seat) for seat in record.seats}
        return " ".join(part for part in (f"Game: {engine.name} with {rivals}. You are {character.name}.",
                                          engine.describe_for(match.state, names) + ".", f"Status: {status}.",
                                          latest) if part)
    level = engine.level_for(match.state, mine) if is_stepwise(engine) else match.difficulty

    def did(move: GameMove) -> str:
        if not hasattr(engine, "describe_event"):
            return f"took {engine.describe_move(engine.parse_move(move.action))}"
        # With several companions, "captured one" doesn't say whose.
        hit = [who(item["seat"]) for item in move.action.get("captured", ())] if others else []
        return engine.describe_event(move.action) + (f" (from {' and '.join(hit)})" if hit else "")

    # A round at a full table is at least twice as long as one between two players.
    moves = "; ".join(f"{who(move.seat)} {did(move)}" for move in record.moves[-8 if others else -4:])
    marks = {seat.seat: seat.marker for seat in record.seats}
    rivals = " and ".join(["the user", *others.values()])
    plays = "".join(f", {name} plays {marks[seat]}" for seat, name in others.items())
    parts = [f"Game: {engine.name} against {rivals}, difficulty {engine.levels[level].label}.",
             f"You are {character.name} and play {marks[mine]}; the user plays {marks[HUMAN]}{plays}.",
             engine.describe(match.state) + ".", f"Status: {status}.",
             f"Recent moves: {moves or 'none yet'}."]
    if latest:
        parts.append(latest)
    return " ".join(parts)


def ensure_talk_open(record: MatchRecord) -> None:
    """Table talk waits while a quiz question is open, so nobody can hint at the answer."""
    engine = GAMES[record.match.game]
    if is_talking(engine):
        raise AppError("Talk in the game itself: everything said there is shared.", code="talk_in_game", status_code=409)
    if is_timed(engine) and record.match.status == ACTIVE and not engine.talk_open(record.match.state):
        raise AppError("Table talk opens again once this question closes.", code="question_open", status_code=409)


async def reserve_chat_turn(db: AsyncSession, user_id: str, match_id: str) -> int:
    """Count a chat message against the match allowance and return how many remain afterwards."""
    limit = settings.games_chat_per_match
    used = await repository.reserve_chat_turn(db, user_id, match_id, limit)
    if used is None:
        await db.rollback()
        raise RateLimitedError(60, "Start a new match to keep chatting.",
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
