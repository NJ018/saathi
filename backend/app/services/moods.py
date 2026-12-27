"""Mood Insights' cloud mood history (docs/MOOD_INSIGHTS.md#cloud-mood-history).

Built like My Diary's cloud journal (app.services.diary). Check-ins reach the server only when an account
has turned the cloud mood history on and the user saves or imports them. Nothing here moves check-ins on
its own, and nothing here reads, analyses or sends notes anywhere. Notes are stored exactly as received.

* Limits. `repository.reserve` checks the switch, the generation and the per-account and deployment-wide
  limits and moves the totals in one statement; the check-in write follows in the same transaction.
* Home's quick check-in. A day has at most one live check-in made on Home (or imported from Home's old
  storage). `uq_mood_checkins_home_day` enforces it; a second device's answers 409 `mood_home_exists` with
  the first, and the user chooses.
* Generation, deletion markers, revive, and reads, export and deletion with the history off: as in My Diary.
* Dates. `day` is the local date where the check-in was made and is checked against `recorded_at`: in
  `time_zone` when the server's zone database knows it, or else within the dates on Earth at that moment
  (UTC−12 to UTC+14). `recorded_at` may be at most a day ahead of the server's clock.
"""
import base64
import binascii
import json
import logging
import re
import zoneinfo
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.logging import log_event
from app.db.models import MoodCheckin, MoodSetting, utcnow
from app.repositories import moods as repository
from app.schemas.moods import (MOODS, QUICK_MOODS, QUICK_SOURCES, CalendarDay, CalendarOut, CheckinCreate, CheckinListed,
                               CheckinOut, CheckinPage, CheckinUpdate, ImportIn, ImportOut, ImportResult, Limits,
                               MoodCount, Removed, SettingsIn, SettingsOut, SummaryOut)

logger = logging.getLogger(__name__)
BACKUP_FORMAT, BACKUP_VERSION = "saathi-moods", 1
EARLIEST = datetime(2000, 1, 1, tzinfo=timezone.utc)
RANGE_DAYS = 366
PAGE = 200
UNSUPPORTED = {"mood_unknown", "mood_note_too_long", "mood_date", "mood_time_zone", "validation_error"}
ZONE_NAME = re.compile(r"^[A-Za-z0-9_+\-]+(/[A-Za-z0-9_+\-]+)*$")


class CheckinConflict(ConflictError):
    """409 carrying the cloud's check-in, so the device can show both."""

    def __init__(self, detail: str, current: CheckinOut, code: str = "mood_conflict"):
        super().__init__(detail, code=code, extra={"checkin": current.model_dump(mode="json")})
        self.current = current


def unavailable() -> AppError:
    return NotFoundError("The cloud mood history isn't available on this server.", code="mood_unavailable")


def deleted() -> AppError:
    return AppError("This check-in was deleted from your cloud mood history.", code="mood_deleted", status_code=410)


def not_found() -> AppError:
    return NotFoundError("This check-in isn't in your cloud mood history.", code="mood_not_found")


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def limits() -> Limits:
    return Limits(note_chars=settings.mood_note_chars, checkins=settings.mood_max_checkins,
                  note_bytes=settings.mood_max_note_bytes, import_batch=settings.mood_import_batch,
                  marker_days=settings.mood_marker_days, discuss_chars=settings.mood_discuss_chars,
                  range_days=RANGE_DAYS, page=PAGE)


def settings_out(row: MoodSetting | None) -> SettingsOut:
    return SettingsOut(available=settings.mood_cloud_enabled, enabled=bool(row and row.sync_enabled),
                       generation=row.generation if row else 1, checkin_count=row.checkin_count if row else 0,
                       note_bytes=row.note_bytes if row else 0,
                       consented_at=as_utc(row.consented_at) if row else None, limits=limits())


def checkin_out(row: MoodCheckin) -> CheckinOut:
    return CheckinOut(id=row.id, client_id=row.client_id, mood=row.mood, intensity=row.intensity, note=row.note or "",
                      has_note=bool(row.note), day=row.local_date, recorded_at=as_utc(row.recorded_at),
                      time_zone=row.time_zone, source=row.source, version=row.version, note_bytes=row.note_bytes,
                      created_at=as_utc(row.created_at), updated_at=as_utc(row.updated_at))


def listed(row: MoodCheckin) -> CheckinListed:
    return CheckinListed(id=row.id, client_id=row.client_id, mood=row.mood, intensity=row.intensity,
                         has_note=bool(row.note), day=row.local_date, recorded_at=as_utc(row.recorded_at),
                         time_zone=row.time_zone, source=row.source, version=row.version,
                         created_at=as_utc(row.created_at), updated_at=as_utc(row.updated_at))


def count_bytes(note: str) -> int:
    """What a check-in counts towards the account's limit: the UTF-8 bytes of its note."""
    return len(note.encode())


def require_available() -> None:
    if not settings.mood_cloud_enabled:
        raise unavailable()


# --- Checks ----------------------------------------------------------------------------------------

def check_mood(mood: str, source: str) -> None:
    if mood not in MOODS:
        raise AppError("This mood isn't one JoySide AI knows.", code="mood_unknown", status_code=422)
    if source in QUICK_SOURCES and mood not in QUICK_MOODS:
        raise AppError("A Home check-in uses one of Home's five moods.", code="mood_unknown", status_code=422)


def check_note(note: str) -> None:
    if len(note) > settings.mood_note_chars:
        raise AppError(f"Cloud notes can be up to {settings.mood_note_chars:,} characters. Nothing was cut; the "
                       "check-in is still on your device.", code="mood_note_too_long", status_code=422,
                       extra={"limit": settings.mood_note_chars})


def bad_date(detail: str = "This check-in's date doesn't match the time it was made.") -> AppError:
    return AppError(detail, code="mood_date", status_code=422)


@lru_cache(maxsize=1)
def known_zones() -> frozenset[str]:
    """The server's IANA zone database. Empty when the host has none, and then zones aren't checked."""
    try:
        return frozenset(zoneinfo.available_timezones())
    except OSError:
        return frozenset()


def zone_for(name: str) -> zoneinfo.ZoneInfo | None:
    """The zone to check a date in, or None when the server can't check it. A name that can't be a zone,
    or one a server with a zone database doesn't have, is refused."""
    zones = known_zones()
    if not ZONE_NAME.match(name) or (zones and name not in zones):
        raise AppError("This check-in's time zone isn't one JoySide AI recognises.", code="mood_time_zone", status_code=422)
    if not zones:
        return None
    return zoneinfo.ZoneInfo(name)


def check_time(day: date, recorded_at: datetime | None, time_zone: str | None, source: str, now: datetime) -> None:
    """`day` must be where the check-in was made at `recorded_at`. Only a check-in imported from Home's old
    storage may have no time, and then it has no zone either."""
    if not EARLIEST.date() <= day <= (now + timedelta(hours=14)).date():
        raise bad_date("This check-in's date isn't one JoySide AI can keep.")
    if recorded_at is None:
        if source != "legacy-home" or time_zone is not None:
            raise bad_date("A check-in needs the time it was made.")
        return
    if recorded_at.tzinfo is None:
        raise bad_date("A check-in's time needs its offset from UTC.")
    recorded = as_utc(recorded_at)
    if not EARLIEST <= recorded <= now + timedelta(days=1):
        raise bad_date("This check-in's time is too far from now. Check your device's date and time.")
    zone = zone_for(time_zone) if time_zone is not None else None
    if zone is not None:
        if recorded.astimezone(zone).date() != day:
            raise bad_date()
    elif not (recorded - timedelta(hours=12)).date() <= day <= (recorded + timedelta(hours=14)).date():
        raise bad_date()


def created_time(ms: int | None, now: datetime) -> datetime:
    """The device's own creation time, when it is plausible."""
    if ms is None:
        return now
    try:
        value = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return now
    return value if EARLIEST <= value <= now + timedelta(days=1) else now


async def ensure_settings(db: AsyncSession, user_id: str) -> MoodSetting:
    if row := await repository.settings_row(db, user_id):
        return row
    now = utcnow()
    db.add(MoodSetting(user_id=user_id, sync_enabled=False, generation=1, checkin_count=0, note_bytes=0,
                       created_at=now, updated_at=now))
    try:
        await db.commit()
    except IntegrityError:          # another request made it first
        await db.rollback()
    return await repository.settings_row(db, user_id)


async def why_refused(db: AsyncSession, user_id: str, generation: int, *, enabled: bool, checkins: int,
                      note_bytes: int) -> AppError:
    """After `reserve` refused a write: which condition failed."""
    row = await repository.settings_row(db, user_id)
    if row is None or row.generation != generation:
        return ConflictError("Your cloud mood history changed on another device. Refresh before saving.",
                             code="mood_sync_changed", extra={"settings": settings_out(row).model_dump(mode="json")})
    if enabled and not row.sync_enabled:
        return ConflictError("The cloud mood history is off. Your check-in is still on this device.", code="mood_sync_off",
                             extra={"settings": settings_out(row).model_dump(mode="json")})
    if checkins > 0 and row.checkin_count + checkins > settings.mood_max_checkins:
        return ConflictError(f"Your cloud mood history is full ({settings.mood_max_checkins:,} check-ins). Delete some "
                             "cloud check-ins or keep this one on your device.", code="mood_limit",
                             extra={"limit": "checkins", "allowed": settings.mood_max_checkins})
    if note_bytes > 0 and row.note_bytes + note_bytes > settings.mood_max_note_bytes:
        return ConflictError("Your cloud mood history has no room for more notes. Delete some cloud notes or keep "
                             "this check-in on your device.", code="mood_limit",
                             extra={"limit": "note_bytes", "allowed": settings.mood_max_note_bytes, "used": row.note_bytes})
    return AppError("The cloud mood history can't take more right now. Your check-in is still on your device.",
                    code="mood_storage_full", status_code=507)


async def reserve_or_raise(db: AsyncSession, user_id: str, generation: int, *, enabled: bool, checkins: int,
                           note_bytes: int, now: datetime) -> None:
    total_checkins = settings.mood_total_checkins if checkins > 0 else 0
    total_bytes = settings.mood_total_bytes if note_bytes > 0 else 0
    if total_checkins or total_bytes:
        await repository.lock_deployment(db)
    if not await repository.reserve(db, user_id, generation=generation, checkins=checkins, note_bytes=note_bytes,
                                    enabled=enabled, max_checkins=settings.mood_max_checkins,
                                    max_bytes=settings.mood_max_note_bytes, total_checkins=total_checkins,
                                    total_bytes=total_bytes, now=now):
        await db.rollback()
        raise await why_refused(db, user_id, generation, enabled=enabled, checkins=checkins, note_bytes=note_bytes)


# --- Settings ------------------------------------------------------------------------------------

async def read_settings(db: AsyncSession, user_id: str) -> SettingsOut:
    row = await repository.settings_row(db, user_id)
    if row is not None and await prune_markers(db, user_id):
        row = await repository.settings_row(db, user_id)
    return settings_out(row)


async def change_settings(db: AsyncSession, user_id: str, body: SettingsIn) -> SettingsOut:
    """Turning the history on needs the deployment's flag and the user's consent, and uploads nothing.
    Turning it off stops every write at once and starts a new generation; stored check-ins stay readable,
    exportable and deletable."""
    if body.enabled:
        require_available()
        if not body.consent:
            raise AppError("Turning on the cloud mood history needs your consent.", code="mood_consent_required",
                           status_code=422)
    row = await ensure_settings(db, user_id)
    now = utcnow()
    if body.enabled and not row.sync_enabled:
        if settings.mood_max_accounts:
            await repository.lock_deployment(db)
        if not await repository.enable(db, user_id, now, settings.mood_max_accounts):
            await db.rollback()
            raise ConflictError("The cloud mood history isn't taking new accounts right now. Your check-ins stay on "
                                "this device.", code="mood_cloud_full")
        await db.commit()
        log_event(logger, "mood_sync_enabled")
    elif not body.enabled and row.sync_enabled:
        await repository.advance(db, [user_id], now, sync_enabled=False)
        await db.commit()
        log_event(logger, "mood_sync_disabled")
    return settings_out(await repository.settings_row(db, user_id))


# --- Reading -------------------------------------------------------------------------------------

def check_range(first: date, last: date) -> None:
    if last < first or (last - first).days >= RANGE_DAYS:
        raise AppError(f"Choose a range of up to {RANGE_DAYS} days, ending on or after it starts.", code="mood_range",
                       status_code=422)


def encode_position(row: MoodCheckin) -> str:
    raw = json.dumps({"d": row.local_date.isoformat(), "i": row.id}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_position(cursor: str) -> tuple[date, str]:
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        if not isinstance(payload["i"], str):
            raise ValueError
        return date.fromisoformat(payload["d"]), payload["i"]
    except (binascii.Error, ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise AppError("This page link is no longer valid. Start again from the first page.", code="invalid_cursor",
                       status_code=422) from None


async def list_checkins(db: AsyncSession, user_id: str, first: date, last: date, cursor: str | None,
                        limit: int) -> CheckinPage:
    """Live check-ins in a range, without their notes."""
    check_range(first, last)
    after = decode_position(cursor) if cursor else None
    rows = await repository.page(db, user_id, first, last, limit, after)
    more = len(rows) > limit
    rows = rows[:limit]
    return CheckinPage(items=[listed(row) for row in rows], next_cursor=encode_position(rows[-1]) if more else None)


async def read_checkin(db: AsyncSession, user_id: str, checkin_id: str) -> CheckinOut:
    row = await repository.get(db, user_id, checkin_id)
    if row is None:
        raise not_found()
    if row.deleted_at is not None:
        raise deleted()
    return checkin_out(row)


def latest_first_key(row: MoodCheckin) -> tuple:
    """A day's check-ins in the order they were made, as the device orders them (lib/mood/insights.js): a
    check-in without a time counts as earlier than any with one, then by creation, then by device ID."""
    recorded = as_utc(row.recorded_at)
    return (recorded is not None, recorded or EARLIEST, as_utc(row.created_at), row.client_id)


def average_tenths(total: int, count: int) -> int:
    """`total / count` in tenths, rounded half up, in whole numbers so the device gets the same answer."""
    return (20 * total + count) // (2 * count)


async def summary(db: AsyncSession, user_id: str, first: date, last: date) -> SummaryOut:
    """Counts for a range, with no notes. An average is given per mood only, from at least 3 intensities."""
    check_range(first, last)
    rows = await repository.in_range(db, user_id, first, last)
    moods = []
    for mood in MOODS:
        chosen = [row for row in rows if row.mood == mood]
        if not chosen:
            continue
        rated = [row.intensity for row in chosen if row.intensity is not None]
        average = average_tenths(sum(rated), len(rated)) / 10 if len(rated) >= 3 else None
        moods.append(MoodCount(mood=mood, count=len(chosen), with_intensity=len(rated), average_intensity=average))
    return SummaryOut(from_day=first, to_day=last, checkins=len(rows), days=len({row.local_date for row in rows}),
                      with_intensity=sum(row.intensity is not None for row in rows), moods=moods)


async def calendar(db: AsyncSession, user_id: str, month: str) -> CalendarOut:
    """Each day of a month with check-ins: its latest mood, its count and every mood it had. No notes."""
    first = date.fromisoformat(f"{month}-01")
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    by_day: dict[date, list[MoodCheckin]] = {}
    for row in await repository.in_range(db, user_id, first, last):
        by_day.setdefault(row.local_date, []).append(row)
    days = {}
    for day, rows in sorted(by_day.items()):
        present = {row.mood for row in rows}
        days[day.isoformat()] = CalendarDay(mood=max(rows, key=latest_first_key).mood, count=len(rows),
                                            moods=[mood for mood in MOODS if mood in present])
    return CalendarOut(month=month, days=days)


# --- Writing -------------------------------------------------------------------------------------

def same_checkin(row: MoodCheckin, checkin: CheckinCreate) -> bool:
    return ((row.mood, row.intensity, row.note or "", row.local_date, as_utc(row.recorded_at), row.time_zone, row.source)
            == (checkin.mood, checkin.intensity, checkin.note, checkin.day, as_utc(checkin.recorded_at),
                checkin.time_zone, checkin.source))


def existing_answer(row: MoodCheckin, checkin: CheckinCreate, revive: bool) -> CheckinOut | None:
    """A create for a client ID the cloud already has: the same check-in again, a different version of it,
    or a deleted one."""
    if row.deleted_at is not None:
        if revive:
            return None
        raise deleted()
    if same_checkin(row, checkin):
        return checkin_out(row)
    raise CheckinConflict("This check-in is already in your cloud mood history with different details.",
                          checkin_out(row), code="mood_exists")


def home_taken(row: MoodCheckin) -> CheckinConflict:
    return CheckinConflict("This day already has a Home check-in in your cloud mood history. Choose which one to keep.",
                           checkin_out(row), code="mood_home_exists")


async def create(db: AsyncSession, user_id: str, checkin: CheckinCreate, generation: int,
                 revive: bool = False) -> tuple[CheckinOut, bool]:
    """Save a check-in the user chose to keep in the cloud. Returns it and whether it was new. Repeating the
    same request returns the check-in already saved."""
    require_available()
    now = utcnow()
    check_mood(checkin.mood, checkin.source)
    check_note(checkin.note)
    check_time(checkin.day, checkin.recorded_at, checkin.time_zone, checkin.source, now)
    await ensure_settings(db, user_id)
    existing = await repository.by_client(db, user_id, checkin.client_id)
    if existing is not None and (answer := existing_answer(existing, checkin, revive)):
        return answer, False
    if checkin.source in QUICK_SOURCES and (taken := await repository.quick_for_day(db, user_id, checkin.day)):
        if taken.client_id == checkin.client_id:    # this check-in, committed by another request since the lookup
            return existing_answer(taken, checkin, revive), False
        raise home_taken(taken)
    content = count_bytes(checkin.note)
    await reserve_or_raise(db, user_id, generation, enabled=True, checkins=1, note_bytes=content, now=now)
    values = {"mood": checkin.mood, "intensity": checkin.intensity, "note": checkin.note, "note_bytes": content,
              "recorded_at": checkin.recorded_at, "local_date": checkin.day, "time_zone": checkin.time_zone,
              "source": checkin.source, "updated_at": now}
    if existing is not None:        # a deletion marker the user chose to fill again
        if not await repository.change(db, user_id, existing.id, existing.version, {**values, "deleted_at": None},
                                       deleted=True):
            await db.rollback()
            raise ConflictError("This check-in changed while it was being saved. Try again.", code="mood_conflict")
        try:
            await db.commit()
        except IntegrityError:      # the day's Home check-in arrived meanwhile
            await db.rollback()
            if taken := await repository.quick_for_day(db, user_id, checkin.day):
                raise home_taken(taken) from None
            raise
        return checkin_out(await repository.get(db, user_id, existing.id)), True
    row = MoodCheckin(id=str(uuid4()), user_id=user_id, client_id=checkin.client_id, version=1,
                      created_at=created_time(checkin.created_ms, now), **values)
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:          # the same check-in, or the day's Home check-in, saved at the same time
        await db.rollback()
        if (existing := await repository.by_client(db, user_id, checkin.client_id)) is not None:
            return existing_answer(existing, checkin, revive=False), False
        if checkin.source in QUICK_SOURCES and (taken := await repository.quick_for_day(db, user_id, checkin.day)):
            raise home_taken(taken) from None
        raise
    return checkin_out(row), True


async def update_checkin(db: AsyncSession, user_id: str, checkin_id: str, body: CheckinUpdate) -> CheckinOut:
    """Change the fields sent, if the check-in is still at the version the device saw. Never creates, and
    never changes a check-in's date or source."""
    require_available()
    row = await repository.get(db, user_id, checkin_id)
    if row is None:
        raise not_found()
    if row.deleted_at is not None:
        raise deleted()
    changes = body.model_dump(exclude_unset=True, exclude={"version", "generation"})
    if changes.get("mood", "") is None or changes.get("note", "") is None:
        raise AppError("Send only the fields that changed, each with a value.", code="validation_error", status_code=422)
    now = utcnow()
    retimed = "recorded_at" in changes or "time_zone" in changes
    if retimed:
        if row.source not in QUICK_SOURCES or changes.get("recorded_at") is None:
            raise bad_date("Only a Home check-in takes a new time, when its mood is chosen again.")
        check_time(row.local_date, changes["recorded_at"], changes.get("time_zone"), row.source, now)
    merged = {"mood": row.mood, "intensity": row.intensity, "note": row.note or "", **changes}
    if retimed:
        merged["time_zone"] = changes.get("time_zone")
    else:
        merged["recorded_at"], merged["time_zone"] = row.recorded_at, row.time_zone
    if row.version != body.version:
        current = checkin_out(row)
        # A retry of a change that was already applied gets the saved check-in back.
        if row.version == body.version + 1 and (current.mood, current.intensity, current.note) == (
                merged["mood"], merged["intensity"], merged["note"]) and (
                not retimed or (current.recorded_at, current.time_zone) == (as_utc(merged["recorded_at"]), merged["time_zone"])):
            return current
        raise CheckinConflict("This check-in changed on another device after you opened it.", current)
    if merged["mood"] != row.mood:
        check_mood(merged["mood"], row.source)
    check_note(merged["note"])
    content = count_bytes(merged["note"])
    await reserve_or_raise(db, user_id, body.generation, enabled=True, checkins=0, note_bytes=content - row.note_bytes,
                           now=now)
    if not await repository.change(db, user_id, checkin_id, body.version, {
            "mood": merged["mood"], "intensity": merged["intensity"], "note": merged["note"], "note_bytes": content,
            "recorded_at": merged["recorded_at"], "time_zone": merged["time_zone"], "updated_at": now}):
        await db.rollback()
        latest = await repository.get(db, user_id, checkin_id)
        if latest is None:
            raise not_found()
        if latest.deleted_at is not None:
            raise deleted()
        raise CheckinConflict("This check-in changed on another device after you opened it.", checkin_out(latest))
    await db.commit()
    return checkin_out(await repository.get(db, user_id, checkin_id))


async def remove(db: AsyncSession, user_id: str, checkin_id: str, version: int, generation: int) -> None:
    """Delete a cloud check-in, leaving a marker without its mood, note or date. Allowed with the history off."""
    row = await repository.get(db, user_id, checkin_id)
    if row is None:
        raise not_found()
    if row.deleted_at is not None:
        return
    if row.version != version:
        raise CheckinConflict("This check-in changed on another device after you opened it.", checkin_out(row))
    now = utcnow()
    await reserve_or_raise(db, user_id, generation, enabled=False, checkins=-1, note_bytes=-row.note_bytes, now=now)
    if not await repository.mark_deleted(db, user_id, checkin_id, version, now):
        await db.rollback()
        latest = await repository.get(db, user_id, checkin_id)
        if latest is None or latest.deleted_at is not None:
            return
        raise CheckinConflict("This check-in changed on another device after you opened it.", checkin_out(latest))
    await db.commit()


async def remove_all(db: AsyncSession, user_id: str, generation: int) -> Removed:
    """Delete every cloud check-in and marker and start a new generation, so no device that hasn't refreshed
    can write. Check-ins kept on devices are untouched."""
    row = await repository.settings_row(db, user_id)
    if row is None:
        return Removed(deleted=0, generation=1)
    now = utcnow()
    result = await db.execute(update(MoodSetting).where(
        MoodSetting.user_id == user_id, MoodSetting.generation == generation).values(
        generation=MoodSetting.generation + 1, checkin_count=0, note_bytes=0, updated_at=now))
    if result.rowcount != 1:
        await db.rollback()
        raise await why_refused(db, user_id, generation, enabled=False, checkins=0, note_bytes=0)
    count = await repository.delete_all(db, user_id)
    await db.commit()
    log_event(logger, "mood_deleted_all", checkins=count)
    return Removed(deleted=count, generation=generation + 1)


async def export(db: AsyncSession, user_id: str) -> dict:
    """Every cloud check-in with its note, in the device's record format. Works with the history off."""
    millis = lambda value: int(as_utc(value).timestamp() * 1000)  # noqa: E731
    stamp = lambda value: as_utc(value).isoformat().replace("+00:00", "Z") if value else None  # noqa: E731
    return {"format": BACKUP_FORMAT, "version": BACKUP_VERSION, "exportedAt": utcnow().isoformat(), "checkins": [
        {"id": row.client_id, "mood": row.mood, "intensity": row.intensity, "note": row.note or "",
         "day": row.local_date.isoformat(), "recordedAt": stamp(row.recorded_at), "timeZone": row.time_zone,
         "source": row.source, "createdAt": millis(row.created_at), "updatedAt": millis(row.updated_at),
         "storage": "cloud"}
        for row in await repository.all_live(db, user_id)]}


async def import_checkins(db: AsyncSession, user_id: str, body: ImportIn) -> ImportOut:
    """Save the check-ins the user chose, one at a time, and report each one. Nothing is deleted anywhere.
    Check-ins already saved are skipped, so repeating an import is safe."""
    require_available()
    if len(body.checkins) > settings.mood_import_batch:
        raise AppError(f"Save at most {settings.mood_import_batch} check-ins at a time.", code="mood_import_batch",
                       status_code=422)
    row = await ensure_settings(db, user_id)
    if row.generation != body.generation or not row.sync_enabled:
        raise await why_refused(db, user_id, body.generation, enabled=True, checkins=0, note_bytes=0)
    revive = set(body.revive)
    results: list[ImportResult] = []
    stopped: AppError | None = None
    for raw in body.checkins:
        client_id = raw.get("client_id") if isinstance(raw.get("client_id"), str) else None
        if stopped:
            results.append(ImportResult(client_id=client_id, status="failed", code=stopped.code))
            continue
        try:
            checkin = CheckinCreate.model_validate(raw)
        except ValidationError as error:
            location = error.errors()[0].get("loc", ())
            results.append(ImportResult(client_id=client_id, status="unsupported", code="validation_error",
                                        field=".".join(str(part) for part in location) or None))
            continue
        try:
            saved, created = await create(db, user_id, checkin, body.generation, revive=checkin.client_id in revive)
            results.append(ImportResult(client_id=client_id, status="imported" if created else "skipped", checkin=saved))
        except CheckinConflict as error:
            results.append(ImportResult(client_id=client_id, status="conflict", code=error.code, checkin=error.current))
        except AppError as error:
            if error.code == "mood_deleted":
                results.append(ImportResult(client_id=client_id, status="deleted", code=error.code))
            elif error.code in UNSUPPORTED:
                results.append(ImportResult(client_id=client_id, status="unsupported", code=error.code))
            else:
                results.append(ImportResult(client_id=client_id, status="failed", code=error.code))
                if error.code in ("mood_sync_changed", "mood_sync_off"):
                    stopped = error
    counts = {status: sum(item.status == status for item in results)
              for status in ("imported", "skipped", "conflict", "deleted", "unsupported", "failed")}
    log_event(logger, "mood_imported", **counts)
    return ImportOut(results=results, settings=settings_out(await repository.settings_row(db, user_id)))


# --- Retention -----------------------------------------------------------------------------------

async def prune_markers(db: AsyncSession, user_id: str | None = None) -> int:
    """Remove deletion markers older than `mood_marker_days`, for one account or all of them, and move each
    affected account to a new generation, so a device that last synced before the markers went must refresh
    before it can write, and then only the user can save those check-ins again."""
    now = utcnow()
    cutoff = now - timedelta(days=settings.mood_marker_days)
    accounts = await repository.accounts_with_markers_before(db, cutoff, user_id)
    if not accounts:
        return 0
    removed = await repository.delete_markers_before(db, cutoff, accounts)
    await repository.advance(db, accounts, now)
    await db.commit()
    log_event(logger, "mood_markers_pruned", markers=removed, accounts=len(accounts))
    return removed
