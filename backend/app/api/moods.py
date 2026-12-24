"""Mood Insights: the optional cloud mood history (docs/MOOD_INSIGHTS.md).

Every route needs a signed-in account and touches only that account's rows; another account's check-in ID
answers 404. Check-ins arrive only when the user saves or imports them with the cloud history on. Lists,
the summary and the calendar never carry note text, and no URL carries a note or anything typed. No route
here sends a check-in to a model except `/moods/discuss`, which receives only the text the user chose and
confirmed sharing and handles it as a temporary, text-only chat turn, as My Diary's Discuss does.
"""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, Response

from app.api import chat
from app.api.auth import SignedInAccount
from app.api.deps import AccountWriteLimit, DbSession, limit_account
from app.config import settings
from app.core.errors import AppError
from app.db.models import User
from app.graph.nodes.safety import looks_like_crisis
from app.schemas.chat import ChatRequest
from app.schemas.common import Ok
from app.schemas.moods import (CalendarOut, CheckinCreateIn, CheckinOut, CheckinPage, CheckinUpdate, DiscussIn, DiscussOut,
                               ImportIn, ImportOut, Removed, SettingsIn, SettingsOut, SummaryOut)
from app.services import eligibility, moods, turns

router = APIRouter(prefix="/moods", tags=["moods"], dependencies=[AccountWriteLimit])
CheckinId = Annotated[str, Path(min_length=1, max_length=36)]
Generation = Annotated[int, Query(ge=1)]
From = Annotated[date, Query(alias="from")]
To = Annotated[date, Query(alias="to")]


@router.get("/settings", response_model=SettingsOut)
async def read_settings(account: SignedInAccount, db: DbSession) -> SettingsOut:
    """Whether the cloud mood history is offered and on, its generation, totals and limits."""
    return await moods.read_settings(db, account.id)


@router.put("/settings", response_model=SettingsOut)
async def change_settings(body: SettingsIn, account: SignedInAccount, db: DbSession) -> SettingsOut:
    """Turn the cloud mood history on (with consent) or off. Turning it on uploads nothing."""
    return await moods.change_settings(db, account.id, body)


@router.get("/checkins", response_model=CheckinPage)
async def list_checkins(account: SignedInAccount, db: DbSession, from_day: From, to_day: To,
                        cursor: Annotated[str | None, Query(max_length=512)] = None,
                        limit: Annotated[int, Query(ge=1, le=moods.PAGE)] = moods.PAGE) -> CheckinPage:
    """Cloud check-ins dated within a range of up to 366 days, without their notes."""
    return await moods.list_checkins(db, account.id, from_day, to_day, cursor, limit)


@router.get("/summary", response_model=SummaryOut)
async def read_summary(account: SignedInAccount, db: DbSession, from_day: From, to_day: To) -> SummaryOut:
    """Counts for a range: check-ins, days, and per mood its count and average intensity. No notes."""
    return await moods.summary(db, account.id, from_day, to_day)


@router.get("/calendar", response_model=CalendarOut)
async def read_calendar(account: SignedInAccount, db: DbSession,
                        month: Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]) -> CalendarOut:
    """Each day of a month with check-ins: its latest mood, count and moods. No notes."""
    return await moods.calendar(db, account.id, month)


@router.get("/export")
async def export(account: SignedInAccount, db: DbSession) -> dict:
    """Every cloud check-in with its note. Works with the history off."""
    return await moods.export(db, account.id)


@router.get("/checkins/{checkin_id}", response_model=CheckinOut)
async def read_checkin(checkin_id: CheckinId, account: SignedInAccount, db: DbSession) -> CheckinOut:
    """One check-in with its note."""
    return await moods.read_checkin(db, account.id, checkin_id)


@router.post("/checkins", response_model=CheckinOut, status_code=201)
async def create_checkin(body: CheckinCreateIn, response: Response, account: SignedInAccount, db: DbSession) -> CheckinOut:
    """Save a check-in to the cloud. The same request again returns the saved check-in (200)."""
    checkin, created = await moods.create(db, account.id, body, body.generation)
    if not created:
        response.status_code = 200
    return checkin


@router.patch("/checkins/{checkin_id}", response_model=CheckinOut)
async def update_checkin(checkin_id: CheckinId, body: CheckinUpdate, account: SignedInAccount, db: DbSession) -> CheckinOut:
    """Change a check-in from the version the device saw. Never creates one."""
    return await moods.update_checkin(db, account.id, checkin_id, body)


@router.delete("/checkins/{checkin_id}", response_model=Ok)
async def delete_checkin(checkin_id: CheckinId, account: SignedInAccount, db: DbSession,
                         version: Annotated[int, Query(ge=1)], generation: Generation) -> Ok:
    await moods.remove(db, account.id, checkin_id, version, generation)
    return Ok()


@router.delete("/checkins", response_model=Removed)
async def delete_all(account: SignedInAccount, db: DbSession, generation: Generation) -> Removed:
    """Every cloud check-in. Check-ins kept on devices are untouched."""
    return await moods.remove_all(db, account.id, generation)


@router.post("/import", response_model=ImportOut)
async def import_checkins(body: ImportIn, account: SignedInAccount, db: DbSession) -> ImportOut:
    """Check-ins the user chose to save to the cloud, reported one by one."""
    return await moods.import_checkins(db, account.id, body)


@router.post("/discuss", response_model=DiscussOut, dependencies=[limit_account("chat")])
async def discuss(body: DiscussIn, request: Request, account: SignedInAccount, db: DbSession) -> DiscussOut:
    """One reply about a check-in the user chose to share. Always a temporary, text-only turn: nothing is
    remembered, saved as a detail or written to a checkpoint, no saved details are read, and no check-in,
    note or diary entry is looked up. Works whether or not the cloud mood history is on. Budgeted and
    crisis-checked like any chat turn. The browser keeps the conversation."""
    if len(body.excerpt) > settings.mood_discuss_chars:
        raise AppError(f"Choose up to {settings.mood_discuss_chars:,} characters to share. Nothing was cut.",
                       code="mood_excerpt_too_long", status_code=422, extra={"limit": settings.mood_discuss_chars})
    profile = await db.get(User, account.id)
    character = eligibility.find_character(body.companion)
    eligibility.ensure_eligible(character, profile)
    await db.commit()               # no transaction stays open while the companion answers
    # The quick crisis check reads the message; shared text that needs crisis support gets it too.
    message = f"{body.excerpt}\n\n{body.message}" if looks_like_crisis(body.excerpt) else body.message
    req = ChatRequest(persona=character.key, message=message, remember=False, voice_replies=False, save_details=False,
                      turn_id=body.turn_id, history=body.history)
    thread_id = f"{account.id}:moods:{character.key}"
    recorder = chat.TurnRecorder("moods", character.history_key)
    try:
        async with turns.exclusive_turn(thread_id):
            response, _ = await chat.complete_turn(request, req, account.id, character, profile, thread_id=thread_id,
                                                   recorder=recorder, voice_mode="text", excerpt=body.excerpt,
                                                   excerpt_kind="mood")
    except Exception as error:
        recorder.fail(error)
        raise
    return DiscussOut(reply=response.reply, crisis=response.crisis, ai_notice=response.ai_notice, companion=character.key)
