"""My Diary's cloud journal (docs/MY_DIARY.md).

Entries reach the server only when an account has turned the cloud journal on and the user saves or
imports them; nothing here moves entries on its own, and nothing here reads, analyses or sends diary
text anywhere. Writing is stored exactly as received.

* Limits. `repository.reserve` checks the switch, the generation and the per-account limits and moves
  the totals in one statement; the entry write follows in the same transaction. Two requests at once
  can't both pass a limit. The deployment-wide budget (`diary_total_bytes`) and admission limit
  (`diary_max_accounts`) are checked in the same statements, after a deployment-wide lock on PostgreSQL,
  so requests from different accounts can't pass them together either.
* Generation. Turning the journal off, deleting every cloud entry and removing old deletion markers move
  the account to a new generation. Writes name the generation they were made in; an older one answers
  409 `diary_sync_changed` and the device refreshes before writing again.
* Deletion markers. Deleting an entry keeps a marker with no writing for `diary_marker_days`. Creating
  an entry with a marked client ID answers 410 `diary_deleted`; it is saved again only when the user
  chooses to (`revive`). An update never creates: an unknown entry is 404.
* Reads, export and deletion stay available when the journal is off or the deployment no longer offers
  it, so stored entries can always be downloaded and removed.
"""
import base64
import binascii
import json
import logging
import unicodedata
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.logging import log_event
from app.core.pagination import InvalidCursor, PageParams
from app.db.models import DiaryEntry, DiarySetting, utcnow
from app.repositories import diary as repository
from app.schemas.common import Page
from app.schemas.diary import (CalendarOut, EntryCreate, EntryOut, EntryUpdate, ImportIn, ImportOut, ImportResult,
                               Limits, Removed, SearchIn, SettingsIn, SettingsOut)

logger = logging.getLogger(__name__)
BACKUP_FORMAT, BACKUP_VERSION = "saathi-diary", 1
EARLIEST = datetime(2000, 1, 1, tzinfo=timezone.utc)
UNSUPPORTED = {"diary_entry_too_long", "diary_entry_blank", "validation_error"}


class EntryConflict(ConflictError):
    """409 carrying the cloud's version, so the device can show both versions."""

    def __init__(self, detail: str, current: EntryOut, code: str = "diary_conflict"):
        super().__init__(detail, code=code, extra={"entry": current.model_dump(mode="json")})
        self.current = current


def unavailable() -> AppError:
    return NotFoundError("The cloud journal isn't available on this server.", code="diary_unavailable")


def deleted() -> AppError:
    return AppError("This entry was deleted from the cloud journal.", code="diary_deleted", status_code=410)


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def limits() -> Limits:
    return Limits(body_chars=settings.diary_body_chars, entries=settings.diary_max_entries, bytes=settings.diary_max_bytes,
                  import_batch=settings.diary_import_batch, marker_days=settings.diary_marker_days,
                  discuss_chars=settings.diary_discuss_chars)


def settings_out(row: DiarySetting | None) -> SettingsOut:
    return SettingsOut(available=settings.diary_cloud_enabled, enabled=bool(row and row.sync_enabled),
                       generation=row.generation if row else 1, entry_count=row.entry_count if row else 0,
                       content_bytes=row.content_bytes if row else 0,
                       consented_at=as_utc(row.consented_at) if row else None, limits=limits())


def entry_out(row: DiaryEntry) -> EntryOut:
    return EntryOut(id=row.id, client_id=row.client_id, title=row.title or "", body=row.body or "", day=row.journal_date,
                    mood=row.mood or "", tags=list(row.tags or []), version=row.version, bytes=row.content_bytes,
                    created_at=as_utc(row.created_at), updated_at=as_utc(row.updated_at))


def count_bytes(title: str, body: str, tags: list[str]) -> int:
    """What an entry counts towards the account's limit: the UTF-8 bytes of its title, body and tags."""
    return len(title.encode()) + len(body.encode()) + sum(len(tag.encode()) for tag in tags)


def check_writing(body: str) -> None:
    if not body.strip():
        raise AppError("An entry needs some writing.", code="diary_entry_blank", status_code=422)
    if len(body) > settings.diary_body_chars:
        raise AppError(f"The cloud journal keeps entries of up to {settings.diary_body_chars:,} characters. "
                       "Nothing was cut; the entry is still on your device.", code="diary_entry_too_long",
                       status_code=422, extra={"limit": settings.diary_body_chars})


def require_available() -> None:
    if not settings.diary_cloud_enabled:
        raise unavailable()


async def ensure_settings(db: AsyncSession, user_id: str) -> DiarySetting:
    if row := await repository.settings_row(db, user_id):
        return row
    now = utcnow()
    db.add(DiarySetting(user_id=user_id, sync_enabled=False, generation=1, entry_count=0, content_bytes=0,
                        created_at=now, updated_at=now))
    try:
        await db.commit()
    except IntegrityError:          # another request made it first
        await db.rollback()
    return await repository.settings_row(db, user_id)


async def why_refused(db: AsyncSession, user_id: str, generation: int, *, enabled: bool, entries: int,
                      content: int) -> AppError:
    """After `reserve` refused a write: which condition failed."""
    row = await repository.settings_row(db, user_id)
    if row is None or row.generation != generation:
        return ConflictError("Your cloud journal changed on another device. Refresh before saving.",
                             code="diary_sync_changed", extra={"settings": settings_out(row).model_dump(mode="json")})
    if enabled and not row.sync_enabled:
        return ConflictError("The cloud journal is off. Your entry is still on this device.", code="diary_sync_off",
                             extra={"settings": settings_out(row).model_dump(mode="json")})
    if entries > 0 and row.entry_count + entries > settings.diary_max_entries:
        return ConflictError(f"Your cloud journal is full ({settings.diary_max_entries:,} entries). "
                             "Delete some cloud entries or keep this one on your device.", code="diary_quota_entries")
    if (content > 0 and row.content_bytes + content <= settings.diary_max_bytes and settings.diary_total_bytes
            and await repository.total_bytes(db) + content > settings.diary_total_bytes):
        return AppError("The cloud journal can't take more writing right now. Your entry is still on your device.",
                        code="diary_storage_full", status_code=507)
    return ConflictError("Your cloud journal has no room for this much writing. Delete some cloud entries or keep "
                         "this one on your device.", code="diary_quota_bytes",
                         extra={"limit": settings.diary_max_bytes, "used": row.content_bytes})


async def reserve_or_raise(db: AsyncSession, user_id: str, generation: int, *, enabled: bool, entries: int,
                           content: int, now: datetime) -> None:
    budget = settings.diary_total_bytes if content > 0 else 0
    if budget:
        await repository.lock_deployment(db)
    if not await repository.reserve(db, user_id, generation=generation, entries=entries, content=content,
                                    enabled=enabled, max_entries=settings.diary_max_entries,
                                    max_bytes=settings.diary_max_bytes, total_bytes=budget, now=now):
        await db.rollback()
        raise await why_refused(db, user_id, generation, enabled=enabled, entries=entries, content=content)


# --- Settings ------------------------------------------------------------------------------------

async def read_settings(db: AsyncSession, user_id: str) -> SettingsOut:
    row = await repository.settings_row(db, user_id)
    if row is not None and await prune_markers(db, user_id):
        row = await repository.settings_row(db, user_id)
    return settings_out(row)


async def change_settings(db: AsyncSession, user_id: str, body: SettingsIn) -> SettingsOut:
    """Turning the journal on needs the deployment's flag and the user's consent, and uploads nothing.
    Turning it off stops every write at once and starts a new generation; stored entries stay readable,
    exportable and deletable."""
    if body.enabled:
        require_available()
        if not body.consent:
            raise AppError("Turning on the cloud journal needs your consent.", code="diary_consent_required",
                           status_code=422)
    row = await ensure_settings(db, user_id)
    now = utcnow()
    if body.enabled and not row.sync_enabled:
        if settings.diary_max_accounts:
            await repository.lock_deployment(db)
        if not await repository.enable(db, user_id, now, settings.diary_max_accounts):
            await db.rollback()
            raise ConflictError("The cloud journal isn't taking new accounts right now. Your diary stays on this device.",
                                code="diary_cloud_full")
        await db.commit()
        log_event(logger, "diary_sync_enabled")
    elif not body.enabled and row.sync_enabled:
        await repository.advance(db, [user_id], now, sync_enabled=False)
        await db.commit()
        log_event(logger, "diary_sync_disabled")
    return settings_out(await repository.settings_row(db, user_id))


# --- Entries -------------------------------------------------------------------------------------

def encode_position(row: DiaryEntry) -> str:
    raw = json.dumps({"d": row.journal_date.isoformat(), "c": as_utc(row.created_at).isoformat(), "i": row.id},
                     separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_position(cursor: str) -> tuple[date, datetime, str]:
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        position = (date.fromisoformat(payload["d"]), as_utc(datetime.fromisoformat(payload["c"])), payload["i"])
        if not isinstance(position[2], str):
            raise ValueError
        return position
    except (binascii.Error, ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise InvalidCursor() from None


def position(row: DiaryEntry) -> tuple[date, datetime, str]:
    return row.journal_date, as_utc(row.created_at), row.id


async def list_entries(db: AsyncSession, user_id: str, params: PageParams) -> Page[EntryOut]:
    after = decode_position(params.cursor) if params.cursor else None
    rows = await repository.page(db, user_id, params.limit, after)
    more = len(rows) > params.limit
    rows = rows[:params.limit]
    return Page(items=[entry_out(row) for row in rows], next_cursor=encode_position(rows[-1]) if more else None)


def folded(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


async def search(db: AsyncSession, user_id: str, body: SearchIn) -> Page[EntryOut]:
    """Finds the query as typed, ignoring case, in the account's own entries. Runs in Python over at most
    `diary_max_entries` rows and `diary_max_bytes` of writing. Every tag asked for must be present."""
    query = folded(body.query.strip())
    wanted = set(body.tags)
    after = decode_position(body.cursor) if body.cursor else None
    matches = []
    for row in await repository.all_live(db, user_id):
        if body.mood and row.mood != body.mood:
            continue
        if wanted - set(row.tags or []):
            continue
        if (body.from_day and row.journal_date < body.from_day) or (body.to_day and row.journal_date > body.to_day):
            continue
        if query and query not in folded("\n".join([row.title or "", row.body or "", *(row.tags or [])])):
            continue
        if after and position(row) >= after:
            continue
        matches.append(row)
        if len(matches) > body.limit:
            break
    more = len(matches) > body.limit
    matches = matches[:body.limit]
    return Page(items=[entry_out(row) for row in matches], next_cursor=encode_position(matches[-1]) if more else None)


async def calendar(db: AsyncSession, user_id: str, month: str) -> CalendarOut:
    first = date.fromisoformat(f"{month}-01")
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    counts = await repository.day_counts(db, user_id, first, last)
    return CalendarOut(month=month, days={day.isoformat(): count for day, count in sorted(counts.items())})


async def read_entry(db: AsyncSession, user_id: str, entry_id: str) -> EntryOut:
    row = await repository.get(db, user_id, entry_id)
    if row is None:
        raise NotFoundError("This entry isn't in your cloud journal.", code="diary_not_found")
    if row.deleted_at is not None:
        raise deleted()
    return entry_out(row)


def created_time(ms: int | None, now: datetime) -> datetime:
    """The device's own creation time, when it is plausible."""
    if ms is None:
        return now
    try:
        value = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return now
    return value if EARLIEST <= value <= now + timedelta(days=1) else now


def same_writing(row: DiaryEntry, entry: EntryCreate) -> bool:
    return ((row.title or "", row.body or "", row.journal_date, row.mood or "", list(row.tags or []))
            == (entry.title, entry.body, entry.day, entry.mood, entry.tags))


async def existing_answer(row: DiaryEntry, entry: EntryCreate, revive: bool) -> EntryOut | None:
    """A create for a client ID the cloud already has: the same entry again, a different version of it,
    or a deleted one."""
    if row.deleted_at is not None:
        if revive:
            return None
        raise deleted()
    if same_writing(row, entry):
        return entry_out(row)
    raise EntryConflict("This entry is already in your cloud journal with different writing.", entry_out(row),
                        code="diary_exists")


async def create(db: AsyncSession, user_id: str, entry: EntryCreate, generation: int,
                 revive: bool = False) -> tuple[EntryOut, bool]:
    """Save an entry the user chose to keep in the cloud. Returns the entry and whether it was new.
    Repeating the same request returns the entry already saved."""
    require_available()
    check_writing(entry.body)
    await ensure_settings(db, user_id)
    existing = await repository.by_client(db, user_id, entry.client_id)
    if existing is not None and (answer := await existing_answer(existing, entry, revive)):
        return answer, False
    content = count_bytes(entry.title, entry.body, entry.tags)
    now = utcnow()
    await reserve_or_raise(db, user_id, generation, enabled=True, entries=1, content=content, now=now)
    values = {"title": entry.title, "body": entry.body, "journal_date": entry.day, "mood": entry.mood,
              "tags": list(entry.tags), "content_bytes": content, "updated_at": now}
    if existing is not None:        # a deletion marker the user chose to fill again
        if not await repository.change(db, user_id, existing.id, existing.version, {**values, "deleted_at": None},
                                       deleted=True):
            await db.rollback()
            raise ConflictError("This entry changed while it was being saved. Try again.", code="diary_conflict")
        await db.commit()
        return entry_out(await repository.get(db, user_id, existing.id)), True
    row = DiaryEntry(id=str(uuid4()), user_id=user_id, client_id=entry.client_id, version=1,
                     created_at=created_time(entry.created_ms, now), **values)
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:          # the same client ID saved by a request running at the same time
        await db.rollback()
        existing = await repository.by_client(db, user_id, entry.client_id)
        if existing is None:
            raise
        return await existing_answer(existing, entry, revive=False), False
    return entry_out(row), True


async def update_entry(db: AsyncSession, user_id: str, entry_id: str, body: EntryUpdate) -> EntryOut:
    """Change the fields sent, if the entry is still at the version the device saw. Never creates."""
    require_available()
    row = await repository.get(db, user_id, entry_id)
    if row is None:
        raise NotFoundError("This entry isn't in your cloud journal.", code="diary_not_found")
    if row.deleted_at is not None:
        raise deleted()
    changes = body.model_dump(exclude_unset=True, exclude={"version", "generation"})
    if any(value is None for value in changes.values()):
        raise AppError("Send only the fields that changed, each with a value.", code="validation_error", status_code=422)
    merged = {"title": row.title or "", "body": row.body or "", "day": row.journal_date, "mood": row.mood or "",
              "tags": list(row.tags or []), **changes}
    if row.version != body.version:
        current = entry_out(row)
        # A retry of a change that was already applied gets the saved entry back.
        if row.version == body.version + 1 and (current.title, current.body, current.day, current.mood,
                                                 current.tags) == tuple(merged[key] for key in
                                                                        ("title", "body", "day", "mood", "tags")):
            return current
        raise EntryConflict("This entry changed on another device after you opened it.", current)
    check_writing(merged["body"])
    content = count_bytes(merged["title"], merged["body"], merged["tags"])
    delta = content - row.content_bytes
    now = utcnow()
    await reserve_or_raise(db, user_id, body.generation, enabled=True, entries=0, content=delta, now=now)
    if not await repository.change(db, user_id, entry_id, body.version, {
            "title": merged["title"], "body": merged["body"], "journal_date": merged["day"], "mood": merged["mood"],
            "tags": merged["tags"], "content_bytes": content, "updated_at": now}):
        await db.rollback()
        latest = await repository.get(db, user_id, entry_id)
        if latest is None:
            raise NotFoundError("This entry isn't in your cloud journal.", code="diary_not_found")
        if latest.deleted_at is not None:
            raise deleted()
        raise EntryConflict("This entry changed on another device after you opened it.", entry_out(latest))
    await db.commit()
    return entry_out(await repository.get(db, user_id, entry_id))


async def remove(db: AsyncSession, user_id: str, entry_id: str, version: int, generation: int) -> None:
    """Delete a cloud entry, leaving a marker without its writing. Allowed with the journal off."""
    row = await repository.get(db, user_id, entry_id)
    if row is None:
        raise NotFoundError("This entry isn't in your cloud journal.", code="diary_not_found")
    if row.deleted_at is not None:
        return
    if row.version != version:
        raise EntryConflict("This entry changed on another device after you opened it.", entry_out(row))
    now = utcnow()
    await reserve_or_raise(db, user_id, generation, enabled=False, entries=-1, content=-row.content_bytes, now=now)
    if not await repository.mark_deleted(db, user_id, entry_id, version, now):
        await db.rollback()
        latest = await repository.get(db, user_id, entry_id)
        if latest is None or latest.deleted_at is not None:
            return
        raise EntryConflict("This entry changed on another device after you opened it.", entry_out(latest))
    await db.commit()


async def remove_all(db: AsyncSession, user_id: str, generation: int) -> Removed:
    """Delete every cloud entry and marker and start a new generation, so no device that hasn't refreshed
    can write. Entries kept on devices are untouched."""
    row = await repository.settings_row(db, user_id)
    if row is None:
        return Removed(deleted=0, generation=1)
    now = utcnow()
    result = await db.execute(update(DiarySetting).where(
        DiarySetting.user_id == user_id, DiarySetting.generation == generation).values(
        generation=DiarySetting.generation + 1, entry_count=0, content_bytes=0, updated_at=now))
    if result.rowcount != 1:
        await db.rollback()
        raise await why_refused(db, user_id, generation, enabled=False, entries=0, content=0)
    count = await repository.delete_all(db, user_id)
    await db.commit()
    log_event(logger, "diary_deleted_all", entries=count)
    return Removed(deleted=count, generation=generation + 1)


async def export(db: AsyncSession, user_id: str) -> dict:
    """Every cloud entry in the same backup format the device uses, so it can be restored there."""
    rows = await repository.all_live(db, user_id)
    millis = lambda value: int(as_utc(value).timestamp() * 1000)  # noqa: E731
    return {"format": BACKUP_FORMAT, "version": BACKUP_VERSION, "exportedAt": utcnow().isoformat(), "entries": [
        {"id": row.client_id, "title": row.title or "", "body": row.body or "", "day": row.journal_date.isoformat(),
         "mood": row.mood or "", "tags": list(row.tags or []), "gratitude": "gratitude" in (row.tags or []),
         "createdAt": millis(row.created_at), "updatedAt": millis(row.updated_at), "storage": "cloud"}
        for row in rows]}


async def import_entries(db: AsyncSession, user_id: str, body: ImportIn) -> ImportOut:
    """Save the entries the user chose, one at a time, and report each one. Nothing is deleted anywhere.
    Entries already saved are skipped, so repeating an import is safe."""
    require_available()
    if len(body.entries) > settings.diary_import_batch:
        raise AppError(f"Import at most {settings.diary_import_batch} entries at a time.", code="diary_import_batch",
                       status_code=422)
    row = await ensure_settings(db, user_id)
    if row.generation != body.generation or not row.sync_enabled:
        raise await why_refused(db, user_id, body.generation, enabled=True, entries=0, content=0)
    revive = set(body.revive)
    results: list[ImportResult] = []
    stopped: AppError | None = None
    for raw in body.entries:
        client_id = raw.get("client_id") if isinstance(raw.get("client_id"), str) else None
        if stopped:
            results.append(ImportResult(client_id=client_id, status="failed", code=stopped.code))
            continue
        try:
            entry = EntryCreate.model_validate(raw)
        except ValidationError as error:
            location = error.errors()[0].get("loc", ())
            results.append(ImportResult(client_id=client_id, status="unsupported", code="validation_error",
                                        field=".".join(str(part) for part in location) or None))
            continue
        try:
            saved, created = await create(db, user_id, entry, body.generation, revive=entry.client_id in revive)
            results.append(ImportResult(client_id=client_id, status="imported" if created else "skipped", entry=saved))
        except EntryConflict as error:
            results.append(ImportResult(client_id=client_id, status="conflict", code=error.code, entry=error.current))
        except AppError as error:
            if error.code == "diary_deleted":
                results.append(ImportResult(client_id=client_id, status="deleted", code=error.code))
            elif error.code in UNSUPPORTED:
                results.append(ImportResult(client_id=client_id, status="unsupported", code=error.code))
            else:
                results.append(ImportResult(client_id=client_id, status="failed", code=error.code))
                if error.code in ("diary_sync_changed", "diary_sync_off"):
                    stopped = error
    counts = {status: sum(item.status == status for item in results)
              for status in ("imported", "skipped", "conflict", "deleted", "unsupported", "failed")}
    log_event(logger, "diary_imported", **counts)
    return ImportOut(results=results, settings=settings_out(await repository.settings_row(db, user_id)))


# --- Retention -----------------------------------------------------------------------------------

async def prune_markers(db: AsyncSession, user_id: str | None = None) -> int:
    """Remove deletion markers older than `diary_marker_days`, for one account or all of them, and move
    each affected account to a new generation: a device that last synced before the markers went can no
    longer tell those entries were deleted, so it must refresh, and then only the user can save them again."""
    now = utcnow()
    cutoff = now - timedelta(days=settings.diary_marker_days)
    accounts = await repository.accounts_with_markers_before(db, cutoff, user_id)
    if not accounts:
        return 0
    removed = await repository.delete_markers_before(db, cutoff, accounts)
    await repository.advance(db, accounts, now)
    await db.commit()
    log_event(logger, "diary_markers_pruned", markers=removed, accounts=len(accounts))
    return removed
