"""My Diary: the optional cloud journal and conversations about a shared excerpt (docs/MY_DIARY.md).

Every route needs a signed-in account and touches only that account's rows; another account's entry ID
answers 404. Entries arrive only when the user saves or imports them with the cloud journal on. No route
here sends diary text to a model except `/diary/discuss`, which receives only the excerpt the user
confirmed and handles it as a temporary, text-only chat turn.
"""
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, Response

from app.api import chat
from app.api.auth import SignedInAccount
from app.api.deps import AccountWriteLimit, DbSession, limit_account
from app.config import settings
from app.core.errors import AppError
from app.core.pagination import PageQuery
from app.db.models import User
from app.graph.nodes.safety import looks_like_crisis
from app.schemas.chat import ChatRequest
from app.schemas.common import Ok, Page
from app.schemas.diary import (CalendarOut, DiscussIn, DiscussOut, EntryCreateIn, EntryOut, EntryUpdate, ImportIn,
                               ImportOut, Removed, SearchIn, SettingsIn, SettingsOut)
from app.services import diary, eligibility, turns

router = APIRouter(prefix="/diary", tags=["diary"], dependencies=[AccountWriteLimit])
EntryId = Annotated[str, Path(min_length=1, max_length=36)]
Generation = Annotated[int, Query(ge=1)]


@router.get("/settings", response_model=SettingsOut)
async def read_settings(account: SignedInAccount, db: DbSession) -> SettingsOut:
    """Whether the cloud journal is offered and on, its generation, totals and limits."""
    return await diary.read_settings(db, account.id)


@router.put("/settings", response_model=SettingsOut)
async def change_settings(body: SettingsIn, account: SignedInAccount, db: DbSession) -> SettingsOut:
    """Turn the cloud journal on (with consent) or off. Turning it on uploads nothing."""
    return await diary.change_settings(db, account.id, body)


@router.get("/entries", response_model=Page[EntryOut])
async def list_entries(account: SignedInAccount, db: DbSession, page: PageQuery) -> Page[EntryOut]:
    """Cloud entries by journal date, newest first."""
    return await diary.list_entries(db, account.id, page)


@router.post("/entries/search", response_model=Page[EntryOut], dependencies=[limit_account("diary_search")])
async def search_entries(body: SearchIn, account: SignedInAccount, db: DbSession) -> Page[EntryOut]:
    """Search terms go in the body so they never appear in a URL or the access log."""
    return await diary.search(db, account.id, body)


@router.get("/calendar", response_model=CalendarOut)
async def read_calendar(account: SignedInAccount, db: DbSession,
                        month: Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]) -> CalendarOut:
    """How many cloud entries each day of a month has."""
    return await diary.calendar(db, account.id, month)


@router.get("/export")
async def export(account: SignedInAccount, db: DbSession) -> dict:
    """Every cloud entry, in the backup format My Diary restores from. Works with the journal off."""
    return await diary.export(db, account.id)


@router.get("/entries/{entry_id}", response_model=EntryOut)
async def read_entry(entry_id: EntryId, account: SignedInAccount, db: DbSession) -> EntryOut:
    return await diary.read_entry(db, account.id, entry_id)


@router.post("/entries", response_model=EntryOut, status_code=201)
async def create_entry(body: EntryCreateIn, response: Response, account: SignedInAccount, db: DbSession) -> EntryOut:
    """Save an entry to the cloud journal. The same request again returns the saved entry (200)."""
    entry, created = await diary.create(db, account.id, body, body.generation)
    if not created:
        response.status_code = 200
    return entry


@router.put("/entries/{entry_id}", response_model=EntryOut)
async def update_entry(entry_id: EntryId, body: EntryUpdate, account: SignedInAccount, db: DbSession) -> EntryOut:
    """Change an entry from the version the device saw. Never creates one."""
    return await diary.update_entry(db, account.id, entry_id, body)


@router.delete("/entries/{entry_id}", response_model=Ok)
async def delete_entry(entry_id: EntryId, account: SignedInAccount, db: DbSession,
                       version: Annotated[int, Query(ge=1)], generation: Generation) -> Ok:
    await diary.remove(db, account.id, entry_id, version, generation)
    return Ok()


@router.delete("/entries", response_model=Removed)
async def delete_all(account: SignedInAccount, db: DbSession, generation: Generation) -> Removed:
    """Every cloud entry. Entries kept on devices are untouched."""
    return await diary.remove_all(db, account.id, generation)


@router.post("/import", response_model=ImportOut)
async def import_entries(body: ImportIn, account: SignedInAccount, db: DbSession) -> ImportOut:
    """Entries the user chose to save to the cloud, reported one by one."""
    return await diary.import_entries(db, account.id, body)


@router.post("/discuss", response_model=DiscussOut, dependencies=[limit_account("chat")])
async def discuss(body: DiscussIn, request: Request, account: SignedInAccount, db: DbSession) -> DiscussOut:
    """One reply about an excerpt the user confirmed sharing. Always a temporary, text-only turn: nothing is
    remembered, saved as a detail or written to a checkpoint, no saved details are read, and no diary
    entry is looked up. Budgeted and crisis-checked like any chat turn. The browser keeps the conversation."""
    if len(body.excerpt) > settings.diary_discuss_chars:
        raise AppError(f"Choose up to {settings.diary_discuss_chars:,} characters to share. Nothing was cut.",
                       code="diary_excerpt_too_long", status_code=422, extra={"limit": settings.diary_discuss_chars})
    profile = await db.get(User, account.id)
    character = eligibility.find_character(body.companion)
    eligibility.ensure_eligible(character, profile)
    await db.commit()               # no transaction stays open while the companion answers
    # The quick crisis check reads the message; an excerpt that needs crisis support gets it too.
    message = f"{body.excerpt}\n\n{body.message}" if looks_like_crisis(body.excerpt) else body.message
    req = ChatRequest(persona=character.key, message=message, remember=False, voice_replies=False, save_details=False,
                      turn_id=body.turn_id, history=body.history)
    thread_id = f"{account.id}:diary:{character.key}"
    recorder = chat.TurnRecorder("diary", character.history_key)
    try:
        async with turns.exclusive_turn(thread_id):
            response, _ = await chat.complete_turn(request, req, account.id, character, profile, thread_id=thread_id,
                                                   recorder=recorder, voice_mode="text", excerpt=body.excerpt)
    except Exception as error:
        recorder.fail(error)
        raise
    return DiscussOut(reply=response.reply, crisis=response.crisis, ai_notice=response.ai_notice, companion=character.key)
