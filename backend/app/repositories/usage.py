"""Data access for daily provider usage counters."""
from datetime import date

from sqlalchemy import case, delete, select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ProviderUsage, utcnow


async def add(db: AsyncSession, user_id: str, day: date, provider: str, metric: str, amount: int) -> int:
    """Atomically add `amount` (floored at zero) to one counter and return its new quantity."""
    insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    now = utcnow()
    total = ProviderUsage.quantity + amount
    statement = insert(ProviderUsage).values(
        user_id=user_id, usage_date=day, provider=provider, metric=metric,
        quantity=max(amount, 0), updated_at=now,
    ).on_conflict_do_update(
        index_elements=[ProviderUsage.user_id, ProviderUsage.usage_date, ProviderUsage.provider, ProviderUsage.metric],
        set_={"quantity": case((total < 0, 0), else_=total), "updated_at": now},
    ).returning(ProviderUsage.quantity)
    return (await db.execute(statement)).scalar_one()


async def quantities(db: AsyncSession, user_id: str, day: date) -> dict[tuple[str, str], int]:
    rows = await db.execute(select(ProviderUsage.provider, ProviderUsage.metric, ProviderUsage.quantity).where(
        ProviderUsage.user_id == user_id, ProviderUsage.usage_date == day,
    ))
    return {(provider, metric): quantity for provider, metric, quantity in rows}


async def delete_before(db: AsyncSession, day: date) -> int:
    result = await db.execute(delete(ProviderUsage).where(ProviderUsage.usage_date < day))
    return result.rowcount or 0
