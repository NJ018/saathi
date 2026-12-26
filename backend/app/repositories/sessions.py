"""Data access for sign-in sessions (`auth_sessions`). Every query names the account as well as the session."""
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuthSession


async def for_account(db: AsyncSession, user_id: str, now: datetime) -> list[AuthSession]:
    return list(await db.scalars(select(AuthSession).where(AuthSession.user_id == user_id, AuthSession.expires_at > now)))


async def touch(db: AsyncSession, token_hash: str, now: datetime) -> None:
    await db.execute(update(AuthSession).where(AuthSession.token_hash == token_hash).values(last_seen_at=now))


async def grant(db: AsyncSession, token_hash: str, user_id: str, purpose: str, now: datetime) -> bool:
    """Record a recent confirmation on this session only. False if the session has ended meanwhile."""
    result = await db.execute(update(AuthSession).where(
        AuthSession.token_hash == token_hash, AuthSession.user_id == user_id, AuthSession.expires_at > now,
    ).values(recent_auth_at=now, recent_auth_purpose=purpose))
    return result.rowcount == 1


async def has_grant(db: AsyncSession, token_hash: str, user_id: str, purpose: str, since: datetime) -> bool:
    found = await db.scalar(select(AuthSession.token_hash).where(
        AuthSession.token_hash == token_hash, AuthSession.user_id == user_id,
        AuthSession.recent_auth_purpose == purpose, AuthSession.recent_auth_at > since,
    ))
    return found is not None


async def consume(db: AsyncSession, token_hash: str, user_id: str, purpose: str, since: datetime) -> bool:
    """Use a single-use confirmation. One conditional UPDATE, so of two requests at once only one gets it."""
    result = await db.execute(update(AuthSession).where(
        AuthSession.token_hash == token_hash, AuthSession.user_id == user_id,
        AuthSession.recent_auth_purpose == purpose, AuthSession.recent_auth_at > since,
    ).values(recent_auth_at=None, recent_auth_purpose=None))
    return result.rowcount == 1


async def revoke(db: AsyncSession, user_id: str, token_hashes: list[str]) -> int:
    if not token_hashes:
        return 0
    result = await db.execute(delete(AuthSession).where(
        AuthSession.user_id == user_id, AuthSession.token_hash.in_(token_hashes)))
    return result.rowcount or 0


async def revoke_all(db: AsyncSession, user_id: str, keep: str | None = None) -> int:
    statement = delete(AuthSession).where(AuthSession.user_id == user_id)
    if keep:
        statement = statement.where(AuthSession.token_hash != keep)
    result = await db.execute(statement)
    return result.rowcount or 0
