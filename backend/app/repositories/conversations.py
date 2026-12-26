"""Data access for the conversation registry (`conversation_threads`). Every query names the account."""
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ConversationThread

Thread = ConversationThread


def _insert(db: AsyncSession):
    return sqlite_insert if db.get_bind().dialect.name == "sqlite" else postgres_insert


async def ensure(db: AsyncSession, key: str, user_id: str, history_key: str, now: datetime, generation: int = 1) -> None:
    """Add the conversation if it isn't registered yet. Never changes an existing row."""
    statement = _insert(db)(Thread).values(
        thread_key=key, user_id=user_id, history_key=history_key, generation=generation, deleted_generation=0,
        purged_generation=0, created_at=now, updated_at=now,
    ).on_conflict_do_nothing(index_elements=["thread_key"])
    await db.execute(statement)


async def get(db: AsyncSession, key: str, user_id: str) -> Thread | None:
    return await db.scalar(select(Thread).where(Thread.thread_key == key, Thread.user_id == user_id))


async def get_many(db: AsyncSession, keys: list[str], user_id: str) -> dict[str, Thread]:
    if not keys:
        return {}
    rows = await db.scalars(select(Thread).where(Thread.thread_key.in_(keys), Thread.user_id == user_id))
    return {row.thread_key: row for row in rows}


async def hold(db: AsyncSession, key: str, user_id: str, generation: int, now: datetime) -> bool:
    """Lock the conversation's row until the caller commits, if `generation` is its live, undeleted one."""
    result = await db.execute(update(Thread).where(
        Thread.thread_key == key, Thread.user_id == user_id, Thread.generation == generation,
        Thread.deleted_generation < generation,
    ).values(updated_at=now).execution_options(synchronize_session=False))
    return result.rowcount == 1


async def mark_deleted(db: AsyncSession, user_id: str, now: datetime, *, history_key: str | None = None,
                       key: str | None = None) -> list[str]:
    """Delete the live generation of one conversation, a companion's or all of the account's. Waits for any
    checkpoint write still holding a row. The keys deleted."""
    statement = update(Thread).where(Thread.user_id == user_id, Thread.deleted_generation < Thread.generation)
    if history_key is not None:
        statement = statement.where(Thread.history_key == history_key)
    if key is not None:
        statement = statement.where(Thread.thread_key == key)
    result = await db.execute(statement.values(deleted_generation=Thread.generation, updated_at=now)
                              .returning(Thread.thread_key).execution_options(synchronize_session=False))
    return [row[0] for row in result]


async def restart(db: AsyncSession, key: str, user_id: str, now: datetime) -> int | None:
    """Start the next generation of a deleted conversation. None if it isn't deleted."""
    result = await db.execute(update(Thread).where(
        Thread.thread_key == key, Thread.user_id == user_id, Thread.deleted_generation >= Thread.generation,
    ).values(generation=Thread.deleted_generation + 1, updated_at=now).returning(Thread.generation)
        .execution_options(synchronize_session=False))
    row = result.first()
    return row[0] if row else None


async def raise_generation(db: AsyncSession, key: str, user_id: str, generation: int) -> None:
    """For adopting a checkpoint of a later generation than the row knows about."""
    await db.execute(update(Thread).where(Thread.thread_key == key, Thread.user_id == user_id,
                                          Thread.generation < generation)
                     .values(generation=generation).execution_options(synchronize_session=False))


async def set_purged(db: AsyncSession, key: str, user_id: str, upto: int, now: datetime) -> bool:
    result = await db.execute(update(Thread).where(
        Thread.thread_key == key, Thread.user_id == user_id, Thread.purged_generation < upto,
        Thread.deleted_generation >= upto,
    ).values(purged_generation=upto, updated_at=now).execution_options(synchronize_session=False))
    return result.rowcount == 1


async def unpurged(db: AsyncSession, limit: int, user_id: str | None = None, history_key: str | None = None) -> list[Thread]:
    statement = select(Thread).where(Thread.purged_generation < Thread.deleted_generation)
    if user_id is not None:
        statement = statement.where(Thread.user_id == user_id)
    if history_key is not None:
        statement = statement.where(Thread.history_key == history_key)
    return list(await db.scalars(statement.order_by(Thread.updated_at).limit(limit)))


async def for_account(db: AsyncSession, user_id: str, limit: int) -> list[Thread]:
    return list(await db.scalars(select(Thread).where(Thread.user_id == user_id).order_by(Thread.thread_key).limit(limit)))


async def live_counts(db: AsyncSession, user_id: str) -> dict[str, int]:
    rows = await db.execute(select(Thread.history_key, func.count()).where(
        Thread.user_id == user_id, Thread.deleted_generation < Thread.generation).group_by(Thread.history_key))
    return {history_key: count for history_key, count in rows}


async def count_for_account(db: AsyncSession, user_id: str) -> int:
    return await db.scalar(select(func.count()).select_from(Thread).where(Thread.user_id == user_id)) or 0
