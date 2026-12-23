"""Data access for Relax Together. Every statement is scoped to the signed-in account."""
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageParams, paginate
from app.db.models import RelaxSession, RelaxStory

FINAL = ("completed", "ended")


async def get(db: AsyncSession, user_id: str, session_id: str) -> RelaxSession | None:
    return await db.scalar(select(RelaxSession).where(RelaxSession.id == session_id, RelaxSession.user_id == user_id))


async def by_request(db: AsyncSession, user_id: str, request_id: str) -> RelaxSession | None:
    return await db.scalar(select(RelaxSession).where(RelaxSession.user_id == user_id,
                                                      RelaxSession.request_id == request_id))


async def open_session(db: AsyncSession, user_id: str) -> RelaxSession | None:
    return await db.scalar(select(RelaxSession).where(RelaxSession.user_id == user_id, RelaxSession.open_slot == 1))


async def history(db: AsyncSession, user_id: str, params: PageParams) -> tuple[list[RelaxSession], str | None]:
    statement = select(RelaxSession).where(RelaxSession.user_id == user_id, RelaxSession.status.in_(FINAL))
    return await paginate(db, statement, sort_column=RelaxSession.updated_at, id_column=RelaxSession.id, params=params)


async def finished_since(db: AsyncSession, user_id: str, since: datetime) -> list[RelaxSession]:
    return list(await db.scalars(select(RelaxSession).where(
        RelaxSession.user_id == user_id, RelaxSession.status.in_(FINAL), RelaxSession.completed_at >= since)))


async def delete_session(db: AsyncSession, user_id: str, session_id: str) -> bool:
    result = await db.execute(delete(RelaxSession).where(RelaxSession.id == session_id, RelaxSession.user_id == user_id)
                              .execution_options(synchronize_session=False))
    return bool(result.rowcount)


async def delete_history(db: AsyncSession, user_id: str) -> int:
    result = await db.execute(delete(RelaxSession).where(RelaxSession.user_id == user_id,
                                                         RelaxSession.status.in_(FINAL))
                              .execution_options(synchronize_session=False))
    return result.rowcount or 0


async def delete_finished_before(db: AsyncSession, cutoff: datetime) -> int:
    """Finished records older than the retention period. Unfinished sessions are never touched here."""
    result = await db.execute(delete(RelaxSession).where(RelaxSession.status.in_(FINAL),
                                                         RelaxSession.completed_at < cutoff)
                              .execution_options(synchronize_session=False))
    return result.rowcount or 0


# --- Generated stories ---------------------------------------------------------------------------

async def story(db: AsyncSession, user_id: str, story_id: str) -> RelaxStory | None:
    return await db.scalar(select(RelaxStory).where(RelaxStory.id == story_id, RelaxStory.user_id == user_id))


async def story_by_request(db: AsyncSession, user_id: str, request_id: str) -> RelaxStory | None:
    return await db.scalar(select(RelaxStory).where(RelaxStory.user_id == user_id, RelaxStory.request_id == request_id))


async def live_stories(db: AsyncSession, user_id: str, now: datetime) -> list[RelaxStory]:
    """Accepted stories that haven't expired, newest first."""
    return list(await db.scalars(select(RelaxStory).where(
        RelaxStory.user_id == user_id, RelaxStory.status == "accepted", RelaxStory.expires_at > now,
    ).order_by(RelaxStory.created_at.desc())))


async def stories_started_since(db: AsyncSession, user_id: str, since: datetime) -> int:
    return await db.scalar(select(func.count()).select_from(RelaxStory).where(
        RelaxStory.user_id == user_id, RelaxStory.created_at >= since)) or 0


async def delete_story(db: AsyncSession, user_id: str, story_id: str) -> bool:
    result = await db.execute(delete(RelaxStory).where(RelaxStory.id == story_id, RelaxStory.user_id == user_id)
                              .execution_options(synchronize_session=False))
    return bool(result.rowcount)


async def delete_expired_stories(db: AsyncSession, now: datetime, stale_pending: datetime) -> int:
    """Expired stories, and generations that never finished (a worker stopped mid-request)."""
    result = await db.execute(delete(RelaxStory).where(
        (RelaxStory.expires_at <= now) | ((RelaxStory.status == "pending") & (RelaxStory.created_at < stale_pending)))
        .execution_options(synchronize_session=False))
    return result.rowcount or 0
