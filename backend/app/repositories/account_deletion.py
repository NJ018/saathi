"""Data access for account deletions: the marker and its worker lease, and erasing an account's rows.

Every progress update names the claim it was made under and the lease's end, so a worker whose lease ran
out, or that another worker took over, changes nothing (`advance` returns False and the caller rolls back
everything in that transaction). Erasing goes table by table, children first, in bounded batches, by the
exact account ID (never a prefix), and never touches the totals kept for all accounts (`user_id` "*").
"""
from datetime import datetime

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (AccountDeletion, AuthSession, Base, ChatGroup, ChatGroupImage, ChatGroupMember,
                           ChatGroupMemory, ChatGroupMessage, ConversationThread, DiaryEntry, DiarySetting, GameMatch,
                           GameMove, GameParticipant, MemorySetting, MoodCheckin, MoodSetting, ProviderUsage,
                           RelaxSession, RelaxStory, UsageEvent, User)
from app.repositories import memories

Row = AccountDeletion


async def get(db: AsyncSession, user_id: str) -> Row | None:
    return await db.scalar(select(Row).where(Row.user_id == user_id))


async def by_token(db: AsyncSession, token_hash: str) -> Row | None:
    return await db.scalar(select(Row).where(Row.status_token_hash == token_hash))


async def claim(db: AsyncSession, claim_id: str, now: datetime, until: datetime, limit: int = 1) -> list[str]:
    """Take up to `limit` due deletions that no live lease holds. The UPDATE repeats the conditions, so two
    workers can't both take one: the second finds it no longer matches."""
    open_lease = or_(Row.claimed_until.is_(None), Row.claimed_until < now)
    due = select(Row.user_id).where(Row.status == "pending", Row.next_run_at <= now, open_lease) \
        .order_by(Row.next_run_at).limit(limit)
    if db.get_bind().dialect.name == "postgresql":
        due = due.with_for_update(skip_locked=True)
    result = await db.execute(update(Row).where(Row.user_id.in_(due.scalar_subquery()), Row.status == "pending",
                                                open_lease)
                              .values(claim_id=claim_id, claimed_until=until, updated_at=now)
                              .returning(Row.user_id).execution_options(synchronize_session=False))
    return [row[0] for row in result]


def _held(user_id: str, claim_id: str, now: datetime):
    return (Row.user_id == user_id, Row.claim_id == claim_id, Row.claimed_until > now, Row.status == "pending")


async def advance(db: AsyncSession, user_id: str, claim_id: str, now: datetime, until: datetime, **values) -> bool:
    """Record progress (and renew the lease) only while `claim_id` holds a live lease. Locks the marker's row
    until the caller commits, so the lease can't change hands in between."""
    result = await db.execute(update(Row).where(*_held(user_id, claim_id, now))
                              .values(claimed_until=until, updated_at=now, **values)
                              .execution_options(synchronize_session=False))
    return result.rowcount == 1


async def release(db: AsyncSession, user_id: str, claim_id: str, now: datetime, next_run_at: datetime,
                  error: str | None) -> bool:
    """Give the deletion back after a failed attempt, to be tried again at `next_run_at`."""
    result = await db.execute(update(Row).where(*_held(user_id, claim_id, now)).values(
        claim_id=None, claimed_until=None, attempts=Row.attempts + 1, last_error=error, next_run_at=next_run_at,
        updated_at=now).execution_options(synchronize_session=False))
    return result.rowcount == 1


async def complete(db: AsyncSession, user_id: str, claim_id: str, now: datetime) -> bool:
    result = await db.execute(update(Row).where(*_held(user_id, claim_id, now)).values(
        status="completed", stage="done", completed_at=now, claim_id=None, claimed_until=None, last_error=None,
        updated_at=now).execution_options(synchronize_session=False))
    return result.rowcount == 1


async def prune_completed(db: AsyncSession, before: datetime) -> list[tuple[str, str]]:
    """Forget completed deletions finished before `before`: the (account, deletion) pairs removed."""
    result = await db.execute(delete(Row).where(Row.status == "completed", Row.completed_at < before)
                              .returning(Row.user_id, Row.deletion_id).execution_options(synchronize_session=False))
    return [(row[0], row[1]) for row in result]


async def all_markers(db: AsyncSession) -> list[Row]:
    return list(await db.scalars(select(Row).order_by(Row.user_id)))


# --- Erasing -------------------------------------------------------------------------------------------------

def _in_matches(user_id: str):
    return select(GameMatch.id).where(GameMatch.user_id == user_id)


def _in_groups(user_id: str):
    return select(ChatGroup.id).where(ChatGroup.user_id == user_id)


def plan(user_id: str) -> list[tuple[str, object, object]]:
    """(table, primary key column, condition) for every table holding the account's rows, children first.
    `coverage` checks that this names every table the application has, except the markers themselves. Saved
    details' table is named only by the Memory Lane modules (tests/test_memory_lane_recall.py)."""
    scopes = [
        (GameMove.id, GameMove.match_id.in_(_in_matches(user_id))),
        (GameParticipant.id, GameParticipant.match_id.in_(_in_matches(user_id))),
        (GameMatch.id, GameMatch.user_id == user_id),
        (ChatGroupMessage.id, ChatGroupMessage.group_id.in_(_in_groups(user_id))),
        (ChatGroupMemory.id, ChatGroupMemory.group_id.in_(_in_groups(user_id))),
        (ChatGroupMember.id, ChatGroupMember.group_id.in_(_in_groups(user_id))),
        (ChatGroupImage.group_id, ChatGroupImage.group_id.in_(_in_groups(user_id))),
        (ChatGroup.id, ChatGroup.user_id == user_id),
        memories.account_scope(user_id),
        (MemorySetting.user_id, MemorySetting.user_id == user_id),
        (DiaryEntry.id, DiaryEntry.user_id == user_id),
        (DiarySetting.user_id, DiarySetting.user_id == user_id),
        (MoodCheckin.id, MoodCheckin.user_id == user_id),
        (MoodSetting.user_id, MoodSetting.user_id == user_id),
        (RelaxStory.id, RelaxStory.user_id == user_id),
        (RelaxSession.id, RelaxSession.user_id == user_id),
        (UsageEvent.id, UsageEvent.user_id == user_id),
        (ProviderUsage.id, ProviderUsage.user_id == user_id),
        (ConversationThread.thread_key, ConversationThread.user_id == user_id),
        (AuthSession.token_hash, AuthSession.user_id == user_id),
        (User.id, User.id == user_id),
    ]
    return [(column.class_.__tablename__, column, condition) for column, condition in scopes]


# Tables that hold no account's data: the deletion markers themselves, and the deployment's ledger binding.
NOT_ACCOUNT_DATA = frozenset({AccountDeletion.__tablename__, "deployment_ledger"})


def coverage() -> set[str]:
    """Application tables that hold rows and aren't in the erase plan. Must be empty."""
    planned = {table for table, _, _ in plan("coverage-check")}
    return set(Base.metadata.tables) - planned - NOT_ACCOUNT_DATA


async def erase_batch(db: AsyncSession, column, condition, size: int) -> int:
    """Delete up to `size` of one table's rows for the account. The number deleted."""
    table = column.class_
    keys = select(column).where(condition).limit(size).scalar_subquery()
    result = await db.execute(delete(table).where(column.in_(keys)).execution_options(synchronize_session=False))
    return result.rowcount or 0


async def remaining(db: AsyncSession, user_id: str) -> dict[str, int]:
    """Rows left for the account, by table, for every table in the plan."""
    counts = {}
    for table, column, condition in plan(user_id):
        count = await db.scalar(select(func.count()).select_from(column.class_).where(condition))
        if count:
            counts[table] = count
    return counts
