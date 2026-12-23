"""Relax Together: the content catalogue, activity sessions, history and statistics.

Sessions belong to the signed-in account; another account's session ID answers 404. The server keeps
time: clients send the action and the version they last saw, never elapsed times. Nothing on these
routes calls a model except the story, narration and conversation routes, which reserve the usual
daily budget first (see docs/RELAX_TOGETHER.md).
"""
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request

from app.api import chat
from app.api.auth import SignedInAccount
from app.api.deps import AccountWriteLimit, DbSession, limit_account
from app.config import settings
from app.core.pagination import PageQuery
from app.relax import catalog
from app.personas.registry import CHARACTERS
from app.schemas.chat import HISTORY_ITEMS, ChatRequest
from app.schemas.common import Ok, Page
from app.schemas.relax import (ActionIn, CurrentOut, Deleted, GeneratedStoryOut, Language, NarrationIn, NarrationOut,
                               SessionCreate, SessionOut, SessionPatch, SessionSummary, StatsOut, StoryCreate,
                               StoryLibrary, StoryOut, TalkIn, TalkOut, VersionIn, WordsIn)
from app.services import relax, relax_stories, turns

router = APIRouter(prefix="/relax", tags=["relax"], dependencies=[AccountWriteLimit])
SessionId = Annotated[str, Path(min_length=1, max_length=36)]
StoryId = Annotated[str, Path(pattern=r"^[a-z0-9-]{2,40}$")]


@router.get("/catalog")
async def read_catalog(_account: SignedInAccount) -> dict:
    """Activities and their limits, scenes, sounds, story titles, relaxation scripts, prompts and cues."""
    return {**catalog.build(), "retention": {"history_days": settings.relax_history_days,
                                             "story_days": settings.relax_story_days}}


@router.get("/sessions/current", response_model=CurrentOut)
async def read_current(account: SignedInAccount, db: DbSession) -> CurrentOut:
    """The account's unfinished session, brought up to date, or null."""
    return CurrentOut(session=await relax.current(db, account.id))


@router.post("/sessions", response_model=SessionOut, status_code=201)
async def create_session(body: SessionCreate, account: SignedInAccount, db: DbSession) -> SessionOut:
    return await relax.create(db, account.id, body)


@router.get("/sessions", response_model=Page[SessionSummary])
async def list_history(account: SignedInAccount, db: DbSession, page: PageQuery) -> Page[SessionSummary]:
    """Finished sessions, newest first. Kept for at most a year."""
    return await relax.history(db, account.id, page)


@router.delete("/sessions", response_model=Deleted)
async def delete_history(account: SignedInAccount, db: DbSession) -> Deleted:
    """Every finished record. An unfinished session stays until it is ended or deleted itself."""
    return Deleted(deleted=await relax.delete_history(db, account.id))


@router.get("/stats", response_model=StatsOut)
async def read_stats(account: SignedInAccount, db: DbSession) -> StatsOut:
    return await relax.stats(db, account.id)


@router.get("/sessions/{session_id}", response_model=SessionOut)
async def read_session(session_id: SessionId, account: SignedInAccount, db: DbSession) -> SessionOut:
    return await relax.read(db, account.id, session_id)


@router.patch("/sessions/{session_id}", response_model=SessionOut)
async def patch_session(session_id: SessionId, body: SessionPatch, account: SignedInAccount,
                        db: DbSession) -> SessionOut:
    return await relax.patch(db, account.id, session_id, body)


@router.delete("/sessions/{session_id}", response_model=Ok)
async def delete_session(session_id: SessionId, account: SignedInAccount, db: DbSession) -> Ok:
    await relax.delete(db, account.id, session_id)
    return Ok()


@router.post("/sessions/{session_id}/actions", response_model=SessionOut)
async def act(session_id: SessionId, body: ActionIn, account: SignedInAccount, db: DbSession) -> SessionOut:
    """start, pause, resume, restart, end, complete, finish, next or skip_break."""
    return await relax.act(db, account.id, session_id, body)


@router.post("/sessions/{session_id}/encourage", response_model=SessionOut)
async def encourage(session_id: SessionId, body: VersionIn, account: SignedInAccount, db: DbSession) -> SessionOut:
    """A line from the companion's own local bank. No model is asked."""
    return await relax.encourage(db, account.id, session_id, body.version)


# --- Stories and narration -----------------------------------------------------------------------

@router.get("/stories", response_model=StoryLibrary)
async def list_stories(account: SignedInAccount, db: DbSession) -> StoryLibrary:
    """Generated stories this account has saved, and how many more it may write today."""
    return await relax_stories.library(db, account.id)


@router.get("/stories/{story_id}", response_model=StoryOut)
async def read_story(story_id: StoryId, account: SignedInAccount, db: DbSession,
                     language: Annotated[Language, Query()] = "english") -> StoryOut:
    """A curated story in one of its languages, or one of this account's accepted generated stories."""
    return await relax_stories.read(db, account.id, story_id, language)


@router.post("/stories", response_model=GeneratedStoryOut, dependencies=[limit_account("chat")])
async def write_story(body: StoryCreate, account: SignedInAccount, db: DbSession) -> GeneratedStoryOut:
    """Write a new story: the writer and a safety reviewer, normally two model requests. Only a story that
    passes every check is saved and returned."""
    return await relax_stories.generate(db, account.id, body)


@router.delete("/stories/{story_id}", response_model=Ok)
async def delete_story(story_id: StoryId, account: SignedInAccount, db: DbSession) -> Ok:
    await relax_stories.delete(db, account.id, story_id)
    return Ok()


@router.post("/narration", response_model=NarrationOut, dependencies=[limit_account("voice")])
async def narrate(body: NarrationIn, account: SignedInAccount, db: DbSession) -> NarrationOut:
    """Read a story aloud by its ID, never arbitrary text. Uses the daily speech budget."""
    return await relax_stories.narrate(db, account.id, body)



@router.post("/sessions/{session_id}/talk", response_model=TalkOut, dependencies=[limit_account("chat")])
async def talk(session_id: SessionId, body: TalkIn, request: Request, account: SignedInAccount, db: DbSession) -> TalkOut:
    """Quiet Conversation, or a gratitude reflection the user chose to share. One chat turn; the browser keeps
    the conversation and the server keeps none of it."""
    row, profile, setting = await relax.conversation(db, account.id, session_id, words=False)
    return await companion_turn(request, account.id, row, profile, setting, body.message, body.turn_id, body.history)


@router.post("/sessions/{session_id}/words", response_model=TalkOut, dependencies=[limit_account("chat")])
async def words(session_id: SessionId, body: WordsIn, request: Request, account: SignedInAccount,
                db: DbSession) -> TalkOut:
    """A few words of encouragement written by the companion, only when asked. One chat turn."""
    row, profile, setting = await relax.conversation(db, account.id, session_id, words=True)
    return await companion_turn(request, account.id, row, profile, setting, relax.WORDS_CUE, body.turn_id, [])


async def companion_turn(request: Request, user_id: str, row, profile, setting: str, message: str, turn_id: str,
                         history: list) -> TalkOut:
    """One reply through the temporary chat pipeline: budgeted, crisis-checked and reviewed like any chat turn,
    in the session's language, with nothing remembered, saved as a detail, or written to a checkpoint or the
    session. One turn at a time per session."""
    character = CHARACTERS[row.companion]
    req = ChatRequest(persona=character.key, message=message, remember=False, voice_replies=False, save_details=False,
                      turn_id=turn_id, history=history[-HISTORY_ITEMS:])
    thread_id = f"{user_id}:relax:{row.id}"
    recorder = chat.TurnRecorder("relax", character.history_key)
    try:
        async with turns.exclusive_turn(thread_id):
            response, _ = await chat.complete_turn(request, req, user_id, character, profile, thread_id=thread_id,
                                                   recorder=recorder, voice_mode="text", language=row.language,
                                                   setting=setting)
    except Exception as error:
        recorder.fail(error)
        raise
    return TalkOut(reply=response.reply, crisis=response.crisis, ai_notice=response.ai_notice, companion=character.key)
