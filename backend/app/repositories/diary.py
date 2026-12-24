"""Data access for My Diary's cloud journal. Every statement is scoped to the signed-in account.

Limits are enforced by `reserve`: one conditional UPDATE of the account's settings row that checks the
switch, the generation and the limits and moves the totals in the same statement. The entry write
follows in the same transaction, and the caller rolls both back if either fails. The settings row is
always changed before an entry row, so concurrent requests lock in the same order.

The deployment-wide limits (a byte budget across accounts and a cap on accounts using the journal) are
read inside the same conditional statement. On PostgreSQL, rows of different accounts don't block each
other, so a write that could pass one of them first takes `lock_deployment`, a transaction-level
advisory lock, before touching any row; SQLite already runs one write at a time.
"""
from datetime import date, datetime

from sqlalchemy import and_, delete, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models import DiaryEntry, DiarySetting


async def settings_row(db: AsyncSession, user_id: str) -> DiarySetting | None:
    return await db.scalar(select(DiarySetting).where(DiarySetting.user_id == user_id)
                           .execution_options(populate_existing=True))


async def lock_deployment(db: AsyncSession) -> None:
    """Serialize writes that could pass a deployment-wide limit, across server processes. Released when
    the transaction commits or rolls back. Take it before any row lock."""
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": "diary-deployment"})


def accounts_using_clause(table=DiarySetting):
    return or_(table.sync_enabled.is_(True), table.entry_count > 0)


async def reserve(db: AsyncSession, user_id: str, *, generation: int, entries: int, content: int, enabled: bool,
                  max_entries: int, max_bytes: int, total_bytes: int = 0, now: datetime) -> bool:
    """Move the totals by `entries` and `content` if the generation matches, the journal is on (when
    `enabled`), and growing totals stay within the limits, including the deployment's `total_bytes`
    budget when it is set (0 means none). Shrinking is always allowed."""
    conditions = [DiarySetting.user_id == user_id, DiarySetting.generation == generation]
    if enabled:
        conditions.append(DiarySetting.sync_enabled.is_(True))
    if entries > 0:
        conditions.append(DiarySetting.entry_count + entries <= max_entries)
    if content > 0:
        conditions.append(DiarySetting.content_bytes + content <= max_bytes)
    if content > 0 and total_bytes:
        every = aliased(DiarySetting)
        conditions.append(select(func.coalesce(func.sum(every.content_bytes), 0)).scalar_subquery() + content
                          <= total_bytes)
    result = await db.execute(update(DiarySetting).where(*conditions).values(
        entry_count=DiarySetting.entry_count + entries, content_bytes=DiarySetting.content_bytes + content,
        updated_at=now).execution_options(synchronize_session=False))
    return result.rowcount == 1


async def total_bytes(db: AsyncSession) -> int:
    """Diary content stored for every account, for the deployment-wide budget."""
    return await db.scalar(select(func.coalesce(func.sum(DiarySetting.content_bytes), 0))) or 0


async def accounts_using(db: AsyncSession) -> int:
    """Accounts with the cloud journal on or with entries still stored, for the admission limit."""
    return await db.scalar(select(func.count()).select_from(DiarySetting).where(accounts_using_clause())) or 0


async def enable(db: AsyncSession, user_id: str, now: datetime, max_accounts: int) -> bool:
    """Turn the journal on, in one statement that also checks the admission limit (0 means none). An
    account already counted, because it is on or still has entries, is always let back in."""
    conditions = [DiarySetting.user_id == user_id]
    if max_accounts:
        every = aliased(DiarySetting)
        using = select(func.count()).select_from(every).where(accounts_using_clause(every)).scalar_subquery()
        conditions.append(or_(accounts_using_clause(), using < max_accounts))
    result = await db.execute(update(DiarySetting).where(*conditions).values(
        sync_enabled=True, consented_at=now, updated_at=now).execution_options(synchronize_session=False))
    return result.rowcount == 1


async def get(db: AsyncSession, user_id: str, entry_id: str) -> DiaryEntry | None:
    """A live entry or a deletion marker."""
    return await db.scalar(select(DiaryEntry).where(DiaryEntry.id == entry_id, DiaryEntry.user_id == user_id)
                           .execution_options(populate_existing=True))


async def by_client(db: AsyncSession, user_id: str, client_id: str) -> DiaryEntry | None:
    return await db.scalar(select(DiaryEntry).where(DiaryEntry.user_id == user_id, DiaryEntry.client_id == client_id)
                           .execution_options(populate_existing=True))


def live(user_id: str):
    return select(DiaryEntry).where(DiaryEntry.user_id == user_id, DiaryEntry.deleted_at.is_(None))


NEWEST_FIRST = (DiaryEntry.journal_date.desc(), DiaryEntry.created_at.desc(), DiaryEntry.id.desc())


async def page(db: AsyncSession, user_id: str, limit: int, after: tuple[date, datetime, str] | None) -> list[DiaryEntry]:
    """Live entries newest first, starting after the (day, created, id) position. One extra row tells
    the caller whether there is another page."""
    statement = live(user_id)
    if after:
        day, created, last_id = after
        statement = statement.where(or_(
            DiaryEntry.journal_date < day,
            and_(DiaryEntry.journal_date == day, DiaryEntry.created_at < created),
            and_(DiaryEntry.journal_date == day, DiaryEntry.created_at == created, DiaryEntry.id < last_id)))
    return list(await db.scalars(statement.order_by(*NEWEST_FIRST).limit(limit + 1)))


async def all_live(db: AsyncSession, user_id: str) -> list[DiaryEntry]:
    return list(await db.scalars(live(user_id).order_by(*NEWEST_FIRST)))


async def day_counts(db: AsyncSession, user_id: str, first: date, last: date) -> dict[date, int]:
    rows = await db.execute(select(DiaryEntry.journal_date, func.count()).where(
        DiaryEntry.user_id == user_id, DiaryEntry.deleted_at.is_(None),
        DiaryEntry.journal_date >= first, DiaryEntry.journal_date <= last).group_by(DiaryEntry.journal_date))
    return {day: count for day, count in rows}


async def change(db: AsyncSession, user_id: str, entry_id: str, version: int, values: dict,
                 deleted: bool = False) -> bool:
    """Apply `values` to an entry still at `version` (a live one, or a marker when `deleted`), and move it
    to the next version."""
    state = DiaryEntry.deleted_at.is_not(None) if deleted else DiaryEntry.deleted_at.is_(None)
    result = await db.execute(update(DiaryEntry).where(
        DiaryEntry.id == entry_id, DiaryEntry.user_id == user_id, DiaryEntry.version == version, state)
        .values(**values, version=DiaryEntry.version + 1).execution_options(synchronize_session=False))
    return result.rowcount == 1


async def mark_deleted(db: AsyncSession, user_id: str, entry_id: str, version: int, now: datetime) -> bool:
    """Turn a live entry into a deletion marker that keeps none of its writing."""
    return await change(db, user_id, entry_id, version, {
        "title": None, "body": None, "journal_date": None, "mood": None, "tags": None, "content_bytes": 0,
        "deleted_at": now, "updated_at": now})


async def delete_all(db: AsyncSession, user_id: str) -> int:
    """Every entry and marker of the account. Its generation goes up in the same transaction."""
    result = await db.execute(delete(DiaryEntry).where(DiaryEntry.user_id == user_id)
                              .execution_options(synchronize_session=False))
    return result.rowcount or 0


async def advance(db: AsyncSession, user_ids: list[str], now: datetime, **values) -> None:
    for start in range(0, len(user_ids), 500):
        await db.execute(update(DiarySetting).where(DiarySetting.user_id.in_(user_ids[start:start + 500])).values(
            generation=DiarySetting.generation + 1, updated_at=now, **values).execution_options(synchronize_session=False))


async def accounts_with_markers_before(db: AsyncSession, cutoff: datetime, user_id: str | None = None) -> list[str]:
    statement = select(DiaryEntry.user_id).where(DiaryEntry.deleted_at < cutoff).distinct()
    if user_id is not None:
        statement = statement.where(DiaryEntry.user_id == user_id)
    return list(await db.scalars(statement))


async def delete_markers_before(db: AsyncSession, cutoff: datetime, user_ids: list[str]) -> int:
    removed = 0
    for start in range(0, len(user_ids), 500):
        result = await db.execute(delete(DiaryEntry).where(
            DiaryEntry.deleted_at < cutoff, DiaryEntry.user_id.in_(user_ids[start:start + 500]))
            .execution_options(synchronize_session=False))
        removed += result.rowcount or 0
    return removed
