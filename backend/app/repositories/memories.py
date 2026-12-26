"""Saved-detail queries. Every one is scoped to the account, and to a companion's history key where named.

Expired details are never returned: reads purge them first, as chat retrieval does.
"""
from sqlalchemy import case, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import SavedMemory, utcnow


async def purge_expired(db: AsyncSession, user_id: str) -> None:
    await db.execute(delete(SavedMemory).where(SavedMemory.user_id == user_id, SavedMemory.expires_at <= utcnow()))


async def get(db: AsyncSession, user_id: str, persona: str, memory_id: str) -> SavedMemory | None:
    return await db.scalar(select(SavedMemory).where(
        SavedMemory.id == memory_id, SavedMemory.user_id == user_id, SavedMemory.persona == persona,
        SavedMemory.expires_at > utcnow()))


async def live(db: AsyncSession, user_id: str, persona: str) -> list[SavedMemory]:
    """One companion's unexpired details, newest first."""
    return list((await db.scalars(select(SavedMemory).where(
        SavedMemory.user_id == user_id, SavedMemory.persona == persona, SavedMemory.expires_at > utcnow(),
    ).order_by(SavedMemory.created_at.desc(), SavedMemory.id))).all())


async def all_live(db: AsyncSession, user_id: str) -> list[SavedMemory]:
    return list((await db.scalars(select(SavedMemory).where(
        SavedMemory.user_id == user_id, SavedMemory.expires_at > utcnow(),
    ).order_by(SavedMemory.persona, SavedMemory.created_at.desc(), SavedMemory.id))).all())


async def kept_counts(db: AsyncSession, user_id: str, persona: str) -> tuple[int, int]:
    """Unexpired kept details for this companion, and for the whole account."""
    row = (await db.execute(select(
        func.coalesce(func.sum(case((SavedMemory.persona == persona, 1), else_=0)), 0), func.count(),
    ).where(SavedMemory.user_id == user_id, SavedMemory.kept.is_(True), SavedMemory.expires_at > utcnow()))).one()
    return int(row[0]), int(row[1])


async def counts_by_scope(db: AsyncSession, user_id: str) -> dict[str, tuple[int, int]]:
    """{history key: (unexpired details, of which kept)}."""
    rows = await db.execute(select(
        SavedMemory.persona, func.count(), func.coalesce(func.sum(case((SavedMemory.kept.is_(True), 1), else_=0)), 0),
    ).where(SavedMemory.user_id == user_id, SavedMemory.expires_at > utcnow()).group_by(SavedMemory.persona))
    return {persona: (int(count), int(kept)) for persona, count, kept in rows}


async def delete_one(db: AsyncSession, user_id: str, persona: str, memory_id: str) -> int:
    result = await db.execute(delete(SavedMemory).where(
        SavedMemory.id == memory_id, SavedMemory.user_id == user_id, SavedMemory.persona == persona))
    return result.rowcount


async def delete_scope(db: AsyncSession, user_id: str, persona: str) -> int:
    result = await db.execute(delete(SavedMemory).where(SavedMemory.user_id == user_id, SavedMemory.persona == persona))
    return result.rowcount


async def delete_all(db: AsyncSession, user_id: str) -> int:
    result = await db.execute(delete(SavedMemory).where(SavedMemory.user_id == user_id))
    return result.rowcount


def account_scope(user_id: str):
    """The table's key and every row of the account, for erasing a deleted account (app.repositories.account_deletion)."""
    return SavedMemory.id, SavedMemory.user_id == user_id
