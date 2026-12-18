"""Play Together games: catalogue, matches, moves, history, statistics and optional table chat.

The server is the authority: clients send the move they intend, never boards,
winners, computer moves or scores. Matches belong to the signed-in account; a
match ID from another account answers 404. Moves and reactions make no model
calls. Only POST /games/matches/{id}/chat and, in talking games (Truth or Dare, Would
You Rather, 20 Questions), POST /games/matches/{id}/speak reach the companion model,
through the usual chat checks and daily usage budget. In dice games the
client asks for a roll and the server rolls. In Chess, companion-move waits for
Stockfish (app.services.stockfish), which runs on this machine and costs nothing.
"""
import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Request

from app.api import chat
from app.api.auth import SignedInAccount
from app.api.deps import AccountWriteLimit, DbSession, limit_account
from app.config import settings
from app.core.errors import AppError
from app.core.pagination import PageQuery
from app.games import GAMES
from app.graph.context import GroupContext
from app.personas.registry import CHARACTERS
from app.schemas.chat import HISTORY_ITEMS, ChatRequest
from app.schemas.common import Ok, Page
from app.schemas.games import (GAME_KEY_PATTERN, GameChatIn, GameChatOut, GameOut, MatchCreate, MatchOut,
                               MatchSummary, MoveIn, PgnOut, RestartIn, StatsOut, TableReply, VersionIn)
from app.db.models import User
from app.services import eligibility, games, group_talk, truth_or_dare, turns, twenty_questions

router = APIRouter(prefix="/games", tags=["games"], dependencies=[AccountWriteLimit])
MatchId = Annotated[str, Path(min_length=1, max_length=36)]
GameKey = Annotated[str, Query(pattern=GAME_KEY_PATTERN)]
recent_answers = turns.RecentAnswers()


@router.get("", response_model=list[GameOut])
async def list_games(_account: SignedInAccount) -> list[GameOut]:
    """Games that can be played for real, with their difficulty levels."""
    return [games.describe_game(engine) for engine in GAMES.values()]


@router.get("/stats", response_model=StatsOut)
async def read_stats(account: SignedInAccount, db: DbSession, game: GameKey = "tic-tac-toe") -> StatsOut:
    return await games.statistics(db, account.id, game)


@router.get("/matches", response_model=Page[MatchSummary])
async def list_matches(account: SignedInAccount, db: DbSession, page: PageQuery,
                       view: Literal["saved", "recent"] = "recent",
                       game: Annotated[str | None, Query(pattern=GAME_KEY_PATTERN)] = None) -> Page[MatchSummary]:
    """`saved`: active or paused matches to resume. `recent`: completed or abandoned ones."""
    return await games.list_matches(db, account.id, view, game, page)


@router.post("/matches", response_model=MatchOut, status_code=201)
async def create_match(body: MatchCreate, account: SignedInAccount, db: DbSession) -> MatchOut:
    return await games.create_match(db, account.id, body)


@router.get("/matches/{match_id}", response_model=MatchOut)
async def read_match(match_id: MatchId, account: SignedInAccount, db: DbSession) -> MatchOut:
    return games.to_view(await games.load(db, account.id, match_id))


@router.get("/matches/{match_id}/pgn", response_model=PgnOut)
async def read_pgn(match_id: MatchId, account: SignedInAccount, db: DbSession) -> PgnOut:
    """A chess match as a PGN file."""
    return await games.read_pgn(db, account.id, match_id)


@router.delete("/matches/{match_id}", response_model=Ok)
async def delete_match(match_id: MatchId, account: SignedInAccount, db: DbSession) -> Ok:
    await games.delete_match(db, account.id, match_id)
    return Ok()


@router.post("/matches/{match_id}/moves", response_model=MatchOut)
async def play_move(match_id: MatchId, body: MoveIn, account: SignedInAccount, db: DbSession) -> MatchOut:
    return await games.play_move(db, account.id, match_id, body)


@router.post("/matches/{match_id}/companion-move", response_model=MatchOut)
async def companion_move(match_id: MatchId, body: VersionIn, account: SignedInAccount, db: DbSession) -> MatchOut:
    return await games.companion_move(db, account.id, match_id, body.version)


@router.post("/matches/{match_id}/pause", response_model=MatchOut)
async def pause(match_id: MatchId, account: SignedInAccount, db: DbSession) -> MatchOut:
    return await games.change_status(db, account.id, match_id, games.PAUSED)


@router.post("/matches/{match_id}/resume", response_model=MatchOut)
async def resume(match_id: MatchId, account: SignedInAccount, db: DbSession) -> MatchOut:
    return await games.change_status(db, account.id, match_id, games.ACTIVE)


@router.post("/matches/{match_id}/abandon", response_model=MatchOut)
async def abandon(match_id: MatchId, account: SignedInAccount, db: DbSession) -> MatchOut:
    return await games.change_status(db, account.id, match_id, games.ABANDONED)


@router.post("/matches/{match_id}/restart", response_model=MatchOut, status_code=201)
async def restart(match_id: MatchId, body: RestartIn, account: SignedInAccount, db: DbSession) -> MatchOut:
    return await games.restart(db, account.id, match_id, body)


@router.post("/matches/{match_id}/speak", response_model=MatchOut, dependencies=[limit_account("chat")])
async def speak(match_id: MatchId, body: VersionIn, request: Request, account: SignedInAccount,
                db: DbSession) -> MatchOut:
    """Talking games: what companions owe the game next, written by the chat pipeline and saved with the
    match. In Truth or Dare, and after a Would You Rather reveal, one line per request; while a Would You
    Rather question is open, every companion's choice at once, each its own request. In 20 Questions, one
    line, guesser's turn or host's answer per request. A companion sees only the game's shared conversation,
    except a 20 Questions host answering, which sees its own mystery and nothing else."""
    user_id = account.id

    async def write(plan: truth_or_dare.Plan, profile: User | None) -> truth_or_dare.Said:
        character = CHARACTERS[plan.speaker]
        recorder = chat.TurnRecorder("game", character.history_key)
        req = ChatRequest(persona=character.key, message=plan.message, remember=False, voice_replies=False,
                          save_details=False, turn_id=plan.turn_id)
        action = getattr(plan, "action", None)
        try:
            response, result = await chat.complete_turn(
                request, req, user_id, character, profile, thread_id=f"{user_id}:game:{match_id}", recorder=recorder,
                voice_mode="text", game_context=plan.game, group=plan.context, transcript=plan.transcript,
                choice=plan.choice, choice_game=getattr(plan, "choice_game", ""), action=action,
                language=plan.language or None)
        except asyncio.CancelledError:
            recorder.finish("failed:provider_timeout")
            raise
        except Exception as error:
            recorder.fail(error)
            raise
        if action is not None:
            return twenty_questions.Said(response.reply, response.crisis, bool(result.get("used_fallback")),
                                         action=result.get("game_action"))
        return truth_or_dare.Said(response.reply, response.crisis, bool(result.get("used_fallback")),
                                  result.get("selected_option") if plan.choice else None)

    return await games.talk(db, user_id, match_id, body.version, write)


@router.post("/matches/{match_id}/chat", response_model=GameChatOut, dependencies=[limit_account("chat")])
async def table_chat(match_id: MatchId, body: GameChatIn, request: Request, account: SignedInAccount,
                     db: DbSession) -> GameChatOut:
    """Optional chat with the companions about the match. Uses the temporary-chat pipeline:
    nothing is checkpointed or stored, and the game state is read-only context. With two or
    more companions at the table it is a conversation they all share."""
    if not settings.games_chat_enabled or settings.games_chat_per_match == 0:
        raise AppError("Chat during games is turned off.", code="game_chat_disabled", status_code=403)
    record = await games.load(db, account.id, match_id)
    games.ensure_talk_open(record)
    if len(record.companions) > 1:
        return await shared_table_chat(record, body, request, account.id, db)
    character, profile = await games.authorize(db, account.id, body.companion or record.companion)
    if character.key not in record.companions.values():
        raise AppError("That companion isn't at this table.", code="not_at_table", status_code=422)
    context = games.game_context(record, character)
    thread_id = f"{account.id}:game:{record.match.id}"
    recorder = chat.TurnRecorder("game", character.history_key)
    req = ChatRequest(persona=character.key, message=body.message, remember=False, voice_replies=False,
                      save_details=False, turn_id=body.turn_id, history=body.history[-HISTORY_ITEMS:])
    try:
        async with turns.exclusive_turn(thread_id):
            remaining = await games.reserve_chat_turn(db, account.id, record.match.id)
            try:
                response = await chat.run_turn(request, req, account.id, character, profile, thread_id=thread_id,
                                               recorder=recorder, voice_mode="text", game_context=context)
            except Exception:
                await games.release_chat_turn(db, account.id, record.match.id)
                raise
    except Exception as error:
        recorder.fail(error)
        raise
    return GameChatOut(reply=response.reply, crisis=response.crisis, ai_notice=response.ai_notice,
                       remaining=remaining, to=character.key,
                       replies=[TableReply(companion=character.key, text=response.reply, crisis=response.crisis)])


def not_at_table() -> AppError:
    return AppError("That companion isn't at this table.", code="not_at_table", status_code=422)


def said_so_far(body: GameChatIn, record: games.MatchRecord, spoken_to: str) -> list[group_talk.Line]:
    """The table talk the user's device sent, as long as every line is from someone at the table."""
    at_table, seen, lines = set(record.companions.values()), set(), []
    for item in body.history:
        # Older clients sent only one companion's side, without saying whose.
        speaker = group_talk.USER if item.role == "user" else item.speaker or spoken_to
        if speaker != group_talk.USER and speaker not in at_table:
            raise not_at_table()
        if (item.id and item.id in seen) or not item.text.strip():
            continue
        seen.add(item.id)
        to = item.to if speaker == group_talk.USER and item.to in at_table | {group_talk.EVERYONE} else None
        lines.append(group_talk.Line(speaker, item.text.strip(), to, item.reaction and speaker != group_talk.USER))
    return lines


async def shared_table_chat(record: games.MatchRecord, body: GameChatIn, request: Request, user_id: str,
                            db: DbSession) -> GameChatOut:
    """Table talk with two or more companions: they all hear it, and any of them may answer.

    One message uses one of the match's allowance however many reply. Each reply is an ordinary chat
    turn with its own budget, safety check and review (app.services.group_talk decides who speaks).
    """
    character = eligibility.find_character(body.companion or record.companion)
    if character.key not in record.companions.values():
        raise not_at_table()
    profile = await games.authorize_table(db, user_id, record.companions.values())
    group = games.table_group(record, profile, said_so_far(body, record, character.key))
    # Read before the first commit, along with everything else the replies need.
    match_id = record.match.id
    state = {key: games.game_context(record, CHARACTERS[key]) for key in group.keys}
    thread_id = f"{user_id}:game:{match_id}"
    recorder = chat.TurnRecorder("game", character.history_key)
    notices = []

    async def speak(key: str, context: GroupContext, transcript: tuple[dict, ...], first: bool) -> group_talk.Reply | None:
        speaker = CHARACTERS[key]
        turn = recorder if first else chat.TurnRecorder("game", speaker.history_key)
        turn.persona = speaker.history_key
        req = ChatRequest(persona=key, message=body.message, remember=False, voice_replies=False, save_details=False,
                          turn_id=body.turn_id)
        try:
            response, result = await chat.complete_turn(request, req, user_id, speaker, profile, thread_id=thread_id,
                                                        recorder=turn, voice_mode="text", game_context=state[key],
                                                        group=context, transcript=transcript)
        except asyncio.CancelledError:
            turn.finish("failed:provider_timeout")
            raise
        except Exception as error:
            turn.fail(error)
            raise
        notices.append(response.ai_notice)
        stock = bool(result.get("used_fallback"))
        if stock and not first:
            return None     # fit to answer the user with, but not to join in with
        return group_talk.Reply(key, response.reply, response.crisis, stock or group_talk.is_serious(result))

    limits = group_talk.Limits(settings.games_talk_max_replies, settings.games_talk_follow_ups,
                               settings.games_talk_cooldown, settings.games_talk_extra_seconds,
                               settings.games_talk_context_chars)
    try:
        async with turns.exclusive_turn(thread_id):
            if answer := recent_answers.find(thread_id, body.turn_id):
                recorder.finish("replayed")
                return answer.model_copy(update={"replayed": True})
            remaining = await games.reserve_chat_turn(db, user_id, match_id)
            try:
                to, replies = await group_talk.converse(body.message, group,
                                                        None if body.everyone else character.key, speak, limits)
            except Exception:
                await games.release_chat_turn(db, user_id, match_id)
                raise
            answer = GameChatOut(reply=replies[0].text, crisis=replies[0].crisis, remaining=remaining, to=to,
                                 ai_notice=next(filter(None, notices), None),
                                 replies=[TableReply(companion=item.speaker, text=item.text, crisis=item.crisis)
                                          for item in replies])
            if not answer.crisis:
                recent_answers.keep(thread_id, body.turn_id, answer)
            return answer
    except Exception as error:
        recorder.fail(error)
        raise


@router.get("/{game}", response_model=GameOut)
async def read_game(game: Annotated[str, Path(pattern=GAME_KEY_PATTERN)], _account: SignedInAccount) -> GameOut:
    return games.describe_game(games.engine_for(game))
