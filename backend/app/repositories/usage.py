"""Data access for daily provider usage counters."""
from datetime import date, datetime

from sqlalchemy import case, delete, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ProviderUsage, UsageEvent, utcnow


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


async def delete_events_before(db: AsyncSession, moment: datetime) -> int:
    result = await db.execute(delete(UsageEvent).where(UsageEvent.created_at < moment))
    return result.rowcount or 0


async def clear_crisis_flags(db: AsyncSession) -> int:
    """Older rows recorded whether a message looked like a crisis. Nothing reads that, so it is cleared."""
    result = await db.execute(update(UsageEvent).where(UsageEvent.crisis.is_(True)).values(crisis=False))
    return result.rowcount or 0
