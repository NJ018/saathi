"""Play Together games: catalogue, matches, moves, history, statistics and optional table chat.

The server is the authority: clients send the move they intend, never boards,
winners, computer moves or scores. Matches belong to the signed-in account; a
match ID from another account answers 404. Moves and reactions make no model
calls. Only POST /games/matches/{id}/chat reaches the companion model, and it
goes through the usual chat checks and daily usage budget. In dice games the
client asks for a roll and the server rolls.
"""
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Request

from app.api import chat
from app.api.auth import SignedInAccount
from app.api.deps import AccountWriteLimit, DbSession, limit_account
from app.config import settings
from app.core.errors import AppError
from app.core.pagination import PageQuery
from app.games import GAMES
from app.schemas.chat import ChatRequest
from app.schemas.common import Ok, Page
from app.schemas.games import (GAME_KEY_PATTERN, GameChatIn, GameChatOut, GameOut, MatchCreate, MatchOut,
                               MatchSummary, MoveIn, RestartIn, StatsOut, VersionIn)
from app.services import games, turns

router = APIRouter(prefix="/games", tags=["games"], dependencies=[AccountWriteLimit])
MatchId = Annotated[str, Path(min_length=1, max_length=36)]
GameKey = Annotated[str, Query(pattern=GAME_KEY_PATTERN)]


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


@router.post("/matches/{match_id}/chat", response_model=GameChatOut, dependencies=[limit_account("chat")])
async def table_chat(match_id: MatchId, body: GameChatIn, request: Request, account: SignedInAccount,
                     db: DbSession) -> GameChatOut:
    """Optional chat with the companion about the match. Uses the temporary-chat pipeline:
    nothing is checkpointed or stored, and the game state is read-only context."""
    if not settings.games_chat_enabled or settings.games_chat_per_match == 0:
        raise AppError("Chat during games is turned off.", code="game_chat_disabled", status_code=403)
    record = await games.load(db, account.id, match_id)
    character, profile = await games.authorize(db, account.id, body.companion or record.companion)
    if character.key not in record.companions.values():
        raise AppError("That companion isn't at this table.", code="not_at_table", status_code=422)
    context = games.game_context(record, character)
    thread_id = f"{account.id}:game:{record.match.id}"
    recorder = chat.TurnRecorder("game", character.history_key)
    req = ChatRequest(persona=character.key, message=body.message, remember=False, voice_replies=False,
                      save_details=False, turn_id=body.turn_id, history=body.history)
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
                       remaining=remaining)


@router.get("/{game}", response_model=GameOut)
async def read_game(game: Annotated[str, Path(pattern=GAME_KEY_PATTERN)], _account: SignedInAccount) -> GameOut:
    return games.describe_game(games.engine_for(game))
