"""Saved details the user manages in Memory Lane and Settings (docs/MEMORY_LANE.md).

No route here calls a model. Every change the user makes raises the account's fence generation first, in
the same transaction, so a chat turn that started earlier saves nothing it captured. Reading, writing,
sharing and exporting a Partner companion's details need an adult profile; deleting never does, so people
can always remove their own data. An update never brings back a deleted or expired detail.
"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.db import memory
from app.db.models import SavedMemory, User, utcnow
from app.personas.registry import CHARACTERS, Character
from app.repositories import memories as repository
from app.schemas.memories import (CompanionCount, DetailCreate, DetailOut, DetailUpdate, ExportDetail, ExportOut, Limits,
                                  SettingsOut, SharingOut, SummaryOut)
from app.services import eligibility

KEEP_DAYS = [30, 90, 365]
REASONS = {
    "length": "A saved detail needs 4 to 200 characters.",
    "characters": "A saved detail must be one line, without control characters.",
    "link": "Saved details can't contain links or email addresses.",
    "not_allowed": ("This looks like something companions shouldn't keep, such as health, relationships, feelings, "
                    "contact details or instructions. You can keep it in your scrapbook instead."),
}
NOT_FOUND = "saved detail not found"


def aware(value: datetime | None) -> datetime | None:
    # SQLite gives these UTC timestamps back without a zone.
    return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value


def detail_out(row: SavedMemory) -> DetailOut:
    return DetailOut(id=row.id, kind=row.kind, quote=row.content, shared=row.is_shared, created_at=aware(row.created_at),
                     expires_at=aware(row.expires_at), version=row.version, kept=row.kept,
                     origin=row.origin if row.origin in {"chat", "manual"} else None,
                     edited_at=aware(row.edited_at), updated_at=aware(row.updated_at))


def invalid(reason: str) -> AppError:
    return AppError(REASONS[reason], code="invalid_detail", status_code=422, extra={"reason": reason})


def allowed(character: Character, profile: User | None) -> bool:
    return not character.category.adults_only or eligibility.is_adult(profile)


async def eligible_scope(db: AsyncSession, account_id: str, persona: str) -> str:
    """The companion's history key, after the same adult check as chatting."""
    character = eligibility.find_character(persona)
    eligibility.ensure_eligible(character, await db.get(User, account_id))
    return character.history_key


def any_scope(persona: str) -> str:
    """The history key, with no eligibility check: for deleting."""
    return eligibility.find_character(persona).history_key


async def ensure_room(db: AsyncSession, account_id: str, scope: str) -> None:
    """Refuse a new kept detail when either limit is reached. Nothing is ever deleted to make room."""
    companion, account = await repository.kept_counts(db, account_id, scope)
    if companion >= settings.memory_kept_items:
        raise ConflictError(f"This companion already keeps {settings.memory_kept_items} details. Delete one to add another.",
                            code="limit_reached", extra={"limit": "companion", "max": settings.memory_kept_items})
    if account >= settings.memory_account_kept_items:
        raise ConflictError(f"Your companions already keep {settings.memory_account_kept_items} details. Delete one to add another.",
                            code="limit_reached", extra={"limit": "account", "max": settings.memory_account_kept_items})


def checked_text(text: str) -> str:
    text = text.strip()
    if reason := memory.detail_problem(text):
        raise invalid(reason)
    return text


async def list_details(db: AsyncSession, account_id: str, persona: str) -> list[DetailOut]:
    scope = await eligible_scope(db, account_id, persona)
    await repository.purge_expired(db, account_id)
    rows = await repository.live(db, account_id, scope)
    await db.commit()
    return [detail_out(row) for row in rows]


async def read_detail(db: AsyncSession, account_id: str, persona: str, memory_id: str) -> DetailOut:
    scope = await eligible_scope(db, account_id, persona)
    row = await repository.get(db, account_id, scope, memory_id)
    if not row:
        raise NotFoundError(NOT_FOUND)
    return detail_out(row)


async def create_detail(db: AsyncSession, account_id: str, body: DetailCreate) -> tuple[DetailOut, bool]:
    """(the detail, whether it is new). The same text again for the same companion, ignoring case, returns
    the existing detail, kept and with the requested sharing and expiry, so a double click or a retry never
    makes a duplicate."""
    scope = await eligible_scope(db, account_id, body.persona)
    text = checked_text(body.quote)
    await memory.advance(db, account_id)
    await repository.purge_expired(db, account_id)
    now = utcnow()
    expires = now + timedelta(days=body.keep_days)
    same = next((row for row in await repository.live(db, account_id, scope) if row.content.casefold() == text.casefold()), None)
    if same:
        if same.kept and same.is_shared == body.shared:
            result = detail_out(same)
            await db.rollback()             # nothing changed, so no in-flight turn is fenced either
            return result, False
        if not same.kept:
            await ensure_room(db, account_id, scope)
            same.kept, same.expires_at = True, expires
        same.is_shared = body.shared
        same.version, same.updated_at = same.version + 1, now
        result = detail_out(same)
        await db.commit()
        return result, False
    await ensure_room(db, account_id, scope)
    row = SavedMemory(id=str(uuid4()), user_id=account_id, persona=scope, kind=body.kind, content=text, is_shared=body.shared,
                      created_at=now, expires_at=expires, version=1, kept=True, origin="manual")
    db.add(row)
    result = detail_out(row)
    await db.commit()
    return result, True


async def edit_detail(db: AsyncSession, account_id: str, memory_id: str, body: DetailUpdate) -> DetailOut:
    scope = await eligible_scope(db, account_id, body.persona)
    text = checked_text(body.quote) if body.quote is not None else None
    await memory.advance(db, account_id)
    await repository.purge_expired(db, account_id)
    row = await repository.get(db, account_id, scope, memory_id)
    if not row:
        raise NotFoundError(NOT_FOUND)
    if row.version != body.version:
        raise ConflictError("This detail changed since you opened it. Check the current version and try again.",
                            code="version_conflict", extra={"current": detail_out(row).model_dump(mode="json")})
    now = utcnow()
    edited = changed = False
    if text is not None and text != row.content:
        if any(other.id != row.id and other.content.casefold() == text.casefold()
               for other in await repository.live(db, account_id, scope)):
            raise ConflictError("This companion already keeps that detail.", code="duplicate_detail")
        row.content, edited = text, True
    if body.kind is not None and body.kind != row.kind:
        row.kind, edited = body.kind, True
    if body.shared is not None and body.shared != row.is_shared:
        row.is_shared, changed = body.shared, True
    if not row.kept and (edited or body.keep_days is not None):
        await ensure_room(db, account_id, scope)
        row.kept, changed = True, True
    if body.keep_days is not None:
        row.expires_at, changed = now + timedelta(days=body.keep_days), True
    if edited:
        row.edited_at = now
    if not (edited or changed):
        result = detail_out(row)
        await db.rollback()
        return result
    row.version, row.updated_at = row.version + 1, now
    result = detail_out(row)
    await db.commit()
    return result


async def change_sharing(db: AsyncSession, account_id: str, memory_id: str, persona: str, shared: bool) -> SharingOut:
    scope = await eligible_scope(db, account_id, persona)
    await memory.advance(db, account_id)
    row = await repository.get(db, account_id, scope, memory_id)
    if not row:
        raise NotFoundError(NOT_FOUND)
    if row.is_shared != shared:
        row.is_shared, row.version, row.updated_at = shared, row.version + 1, utcnow()
    result = SharingOut(shared=row.is_shared, version=row.version)
    await db.commit()
    return result


async def forget_one(db: AsyncSession, account_id: str, memory_id: str, persona: str) -> None:
    scope = any_scope(persona)
    await memory.advance(db, account_id)
    if not await repository.delete_one(db, account_id, scope, memory_id):
        raise NotFoundError(NOT_FOUND)
    await db.commit()


async def forget_companion(db: AsyncSession, account_id: str, persona: str) -> None:
    scope = any_scope(persona)
    await memory.advance(db, account_id)
    await repository.delete_scope(db, account_id, scope)
    await db.commit()


async def forget_all(db: AsyncSession, account_id: str) -> None:
    await memory.advance(db, account_id)
    await repository.delete_all(db, account_id)
    await db.commit()


def scopes(counts: dict[str, tuple[int, int]], profile: User | None) -> list[tuple[Character | None, CompanionCount]]:
    characters = {character.history_key: character for character in CHARACTERS.values()}
    found = []
    for scope, (count, kept) in sorted(counts.items()):
        character = characters.get(scope)
        found.append((character, CompanionCount(persona=character.key if character else scope, count=count, kept=kept,
                                                accessible=bool(character and allowed(character, profile)),
                                                known=character is not None)))
    return found


async def summary(db: AsyncSession, account_id: str) -> SummaryOut:
    """Counts per companion, including Partner scopes this account can't open, so they can be deleted."""
    profile = await db.get(User, account_id)
    await repository.purge_expired(db, account_id)
    counts = await repository.counts_by_scope(db, account_id)
    paused, _ = await memory.read_fence(db, account_id)
    await db.commit()
    return SummaryOut(paused=paused, companions=[count for _, count in scopes(counts, profile)], limits=Limits(
        captured_per_companion=settings.memory_max_items, captured_days=settings.memory_ttl_days,
        kept_per_companion=settings.memory_kept_items, kept_per_account=settings.memory_account_kept_items,
        keep_days=KEEP_DAYS, context_items=settings.memory_context_items))


async def export(db: AsyncSession, account_id: str) -> ExportOut:
    """Every detail the account may open. Scopes it can't open are listed by count only."""
    profile = await db.get(User, account_id)
    await repository.purge_expired(db, account_id)
    rows = await repository.all_live(db, account_id)
    counts = await repository.counts_by_scope(db, account_id)
    await db.commit()
    open_scopes = {character.history_key: character for character, count in scopes(counts, profile) if count.accessible}
    details = [ExportDetail(**detail_out(row).model_dump(), persona=open_scopes[row.persona].key,
                            companion=open_scopes[row.persona].name) for row in rows if row.persona in open_scopes]
    return ExportOut(exported_at=utcnow(), details=details,
                     not_included=[count for _, count in scopes(counts, profile) if not count.accessible])


async def read_settings(db: AsyncSession, account_id: str) -> SettingsOut:
    paused, _ = await memory.read_fence(db, account_id)
    return SettingsOut(paused=paused)


async def change_settings(db: AsyncSession, account_id: str, paused: bool) -> SettingsOut:
    """Pause stops every device using or saving details. Resuming turns nothing on: each device keeps its own
    setting."""
    current, _ = await memory.read_fence(db, account_id)
    if current != paused:
        await memory.advance(db, account_id, paused=paused)
        await db.commit()
    return SettingsOut(paused=paused)
