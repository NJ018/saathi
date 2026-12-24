"""Data access for the cloud mood history. Every statement is scoped to the signed-in account.

The same scheme as My Diary's (app.repositories.diary): `reserve` is one conditional UPDATE of the
account's settings row that checks the switch, the generation and the limits and moves the totals in the
same statement, and the check-in write follows in the same transaction. The settings row is always changed
before a check-in row, so concurrent requests lock in the same order. A write that could pass a
deployment-wide limit first takes `lock_deployment`, a transaction-level advisory lock on PostgreSQL.
"""
from datetime import date, datetime

from sqlalchemy import and_, delete, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models import MoodCheckin, MoodSetting
from app.schemas.moods import QUICK_SOURCES


async def settings_row(db: AsyncSession, user_id: str) -> MoodSetting | None:
    return await db.scalar(select(MoodSetting).where(MoodSetting.user_id == user_id)
                           .execution_options(populate_existing=True))


async def lock_deployment(db: AsyncSession) -> None:
    """Serialize writes that could pass a deployment-wide limit, across server processes. Released when
    the transaction commits or rolls back. Take it before any row lock."""
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": "mood-deployment"})


def accounts_using_clause(table=MoodSetting):
    return or_(table.sync_enabled.is_(True), table.checkin_count > 0)


async def reserve(db: AsyncSession, user_id: str, *, generation: int, checkins: int, note_bytes: int, enabled: bool,
                  max_checkins: int, max_bytes: int, total_checkins: int = 0, total_bytes: int = 0, now: datetime) -> bool:
    """Move the totals by `checkins` and `note_bytes` if the generation matches, the history is on (when
    `enabled`), and growing totals stay within the account's limits and the deployment's (0 means none).
    Shrinking is always allowed."""
    conditions = [MoodSetting.user_id == user_id, MoodSetting.generation == generation]
    if enabled:
        conditions.append(MoodSetting.sync_enabled.is_(True))
    if checkins > 0:
        conditions.append(MoodSetting.checkin_count + checkins <= max_checkins)
    if note_bytes > 0:
        conditions.append(MoodSetting.note_bytes + note_bytes <= max_bytes)
    every = aliased(MoodSetting)
    if checkins > 0 and total_checkins:
        conditions.append(select(func.coalesce(func.sum(every.checkin_count), 0)).scalar_subquery() + checkins
                          <= total_checkins)
    if note_bytes > 0 and total_bytes:
        conditions.append(select(func.coalesce(func.sum(every.note_bytes), 0)).scalar_subquery() + note_bytes
                          <= total_bytes)
    result = await db.execute(update(MoodSetting).where(*conditions).values(
        checkin_count=MoodSetting.checkin_count + checkins, note_bytes=MoodSetting.note_bytes + note_bytes,
        updated_at=now).execution_options(synchronize_session=False))
    return result.rowcount == 1


async def totals(db: AsyncSession) -> tuple[int, int]:
    """Check-ins and note bytes stored for every account, for the deployment-wide limits."""
    row = (await db.execute(select(func.coalesce(func.sum(MoodSetting.checkin_count), 0),
                                   func.coalesce(func.sum(MoodSetting.note_bytes), 0)))).one()
    return int(row[0]), int(row[1])


async def enable(db: AsyncSession, user_id: str, now: datetime, max_accounts: int) -> bool:
    """Turn the history on, in one statement that also checks the admission limit (0 means none). An
    account already counted, because it is on or still has check-ins, is always let back in."""
    conditions = [MoodSetting.user_id == user_id]
    if max_accounts:
        every = aliased(MoodSetting)
        using = select(func.count()).select_from(every).where(accounts_using_clause(every)).scalar_subquery()
        conditions.append(or_(accounts_using_clause(), using < max_accounts))
    result = await db.execute(update(MoodSetting).where(*conditions).values(
        sync_enabled=True, consented_at=now, updated_at=now).execution_options(synchronize_session=False))
    return result.rowcount == 1


async def get(db: AsyncSession, user_id: str, checkin_id: str) -> MoodCheckin | None:
    """A live check-in or a deletion marker."""
    return await db.scalar(select(MoodCheckin).where(MoodCheckin.id == checkin_id, MoodCheckin.user_id == user_id)
                           .execution_options(populate_existing=True))


async def by_client(db: AsyncSession, user_id: str, client_id: str) -> MoodCheckin | None:
    return await db.scalar(select(MoodCheckin).where(MoodCheckin.user_id == user_id, MoodCheckin.client_id == client_id)
                           .execution_options(populate_existing=True))


def live(user_id: str):
    return select(MoodCheckin).where(MoodCheckin.user_id == user_id, MoodCheckin.deleted_at.is_(None))


async def quick_for_day(db: AsyncSession, user_id: str, day: date) -> MoodCheckin | None:
    """The day's live Home check-in, made on Home or imported from Home's old storage."""
    return await db.scalar(live(user_id).where(MoodCheckin.local_date == day, MoodCheckin.source.in_(QUICK_SOURCES))
                           .execution_options(populate_existing=True))


async def page(db: AsyncSession, user_id: str, first: date, last: date, limit: int,
               after: tuple[date, str] | None) -> list[MoodCheckin]:
    """Live check-ins dated `first` to `last`, by date then ID, starting after the (date, id) position. The
    device orders a day's check-ins itself. One extra row tells the caller whether there is another page."""
    statement = live(user_id).where(MoodCheckin.local_date >= first, MoodCheckin.local_date <= last)
    if after:
        day, last_id = after
        statement = statement.where(or_(MoodCheckin.local_date > day,
                                        and_(MoodCheckin.local_date == day, MoodCheckin.id > last_id)))
    return list(await db.scalars(statement.order_by(MoodCheckin.local_date, MoodCheckin.id).limit(limit + 1)))


async def in_range(db: AsyncSession, user_id: str, first: date, last: date) -> list[MoodCheckin]:
    return list(await db.scalars(live(user_id).where(MoodCheckin.local_date >= first, MoodCheckin.local_date <= last)
                                 .order_by(MoodCheckin.local_date, MoodCheckin.id)))


async def all_live(db: AsyncSession, user_id: str) -> list[MoodCheckin]:
    return list(await db.scalars(live(user_id).order_by(MoodCheckin.local_date, MoodCheckin.id)))


async def change(db: AsyncSession, user_id: str, checkin_id: str, version: int, values: dict,
                 deleted: bool = False) -> bool:
    """Apply `values` to a check-in still at `version` (a live one, or a marker when `deleted`), and move it
    to the next version."""
    state = MoodCheckin.deleted_at.is_not(None) if deleted else MoodCheckin.deleted_at.is_(None)
    result = await db.execute(update(MoodCheckin).where(
        MoodCheckin.id == checkin_id, MoodCheckin.user_id == user_id, MoodCheckin.version == version, state)
        .values(**values, version=MoodCheckin.version + 1).execution_options(synchronize_session=False))
    return result.rowcount == 1


async def mark_deleted(db: AsyncSession, user_id: str, checkin_id: str, version: int, now: datetime) -> bool:
    """Turn a live check-in into a deletion marker that keeps none of its mood, note, date, time or source."""
    return await change(db, user_id, checkin_id, version, {
        "mood": None, "intensity": None, "note": None, "note_bytes": 0, "recorded_at": None, "local_date": None,
        "time_zone": None, "source": None, "deleted_at": now, "updated_at": now})


async def delete_all(db: AsyncSession, user_id: str) -> int:
    """Every check-in and marker of the account. Its generation goes up in the same transaction."""
    result = await db.execute(delete(MoodCheckin).where(MoodCheckin.user_id == user_id)
                              .execution_options(synchronize_session=False))
    return result.rowcount or 0


async def advance(db: AsyncSession, user_ids: list[str], now: datetime, **values) -> None:
    for start in range(0, len(user_ids), 500):
        await db.execute(update(MoodSetting).where(MoodSetting.user_id.in_(user_ids[start:start + 500])).values(
            generation=MoodSetting.generation + 1, updated_at=now, **values).execution_options(synchronize_session=False))


async def accounts_with_markers_before(db: AsyncSession, cutoff: datetime, user_id: str | None = None) -> list[str]:
    statement = select(MoodCheckin.user_id).where(MoodCheckin.deleted_at < cutoff).distinct()
    if user_id is not None:
        statement = statement.where(MoodCheckin.user_id == user_id)
    return list(await db.scalars(statement))


async def delete_markers_before(db: AsyncSession, cutoff: datetime, user_ids: list[str]) -> int:
    removed = 0
    for start in range(0, len(user_ids), 500):
        result = await db.execute(delete(MoodCheckin).where(
            MoodCheckin.deleted_at < cutoff, MoodCheckin.user_id.in_(user_ids[start:start + 500]))
            .execution_options(synchronize_session=False))
        removed += result.rowcount or 0
    return removed
