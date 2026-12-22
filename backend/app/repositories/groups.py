"""Data access for Group Chats. Every statement starts from a group owned by the signed-in account.

Child rows are deleted here explicitly as well as by the foreign keys' cascades, because SQLite enforces
foreign keys only when asked to.
"""
from datetime import datetime

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ChatGroup, ChatGroupImage, ChatGroupMember, ChatGroupMemory, ChatGroupMessage

ACTIVE, DELETED = "active", "deleted"


def postgres(db: AsyncSession) -> bool:
    return db.get_bind().dialect.name == "postgresql"


async def lock_account(db: AsyncSession, user_id: str) -> None:
    """Hold every group row of the account until the transaction ends, so that counting the account's
    groups or generations and then writing can't race another worker. SQLite has one writer at a time
    already, so there it does nothing. The rows are locked in id order: in the order a scan finds them, two
    requests could each hold a row the other wants, and PostgreSQL would end one with a deadlock error."""
    if postgres(db):
        await db.execute(select(ChatGroup.id).where(ChatGroup.user_id == user_id).order_by(ChatGroup.id).with_for_update())


async def get_group(db: AsyncSession, user_id: str, group_id: str) -> ChatGroup | None:
    return await db.scalar(select(ChatGroup).where(ChatGroup.id == group_id, ChatGroup.user_id == user_id,
                                                   ChatGroup.status == ACTIVE))


async def by_request(db: AsyncSession, user_id: str, request_id: str) -> ChatGroup | None:
    return await db.scalar(select(ChatGroup).where(ChatGroup.user_id == user_id, ChatGroup.request_id == request_id))


async def templates(db: AsyncSession, user_id: str) -> set[str]:
    """Preset templates the account has, whether in use or deleted."""
    rows = await db.scalars(select(ChatGroup.template).where(ChatGroup.user_id == user_id, ChatGroup.template.is_not(None)))
    return set(rows)


async def active_groups(db: AsyncSession, user_id: str) -> list[ChatGroup]:
    rows = await db.scalars(select(ChatGroup).where(ChatGroup.user_id == user_id, ChatGroup.status == ACTIVE)
                            .order_by(func.coalesce(ChatGroup.last_message_at, ChatGroup.created_at).desc(),
                                      ChatGroup.created_at.desc()))
    return list(rows)


async def count_active(db: AsyncSession, user_id: str) -> int:
    return await db.scalar(select(func.count()).select_from(ChatGroup)
                           .where(ChatGroup.user_id == user_id, ChatGroup.status == ACTIVE))


async def members(db: AsyncSession, group_ids: list[str]) -> dict[str, list[ChatGroupMember]]:
    found: dict[str, list[ChatGroupMember]] = {group_id: [] for group_id in group_ids}
    if group_ids:
        rows = await db.scalars(select(ChatGroupMember).where(ChatGroupMember.group_id.in_(group_ids))
                                .order_by(ChatGroupMember.group_id, ChatGroupMember.position))
        for row in rows:
            found[row.group_id].append(row)
    return found


async def image_details(db: AsyncSession, group_ids: list[str]) -> dict[str, tuple[str, int, int]]:
    """(digest, width, height) of each group's picture, without loading the picture itself."""
    if not group_ids:
        return {}
    rows = await db.execute(select(ChatGroupImage.group_id, ChatGroupImage.digest, ChatGroupImage.width,
                                   ChatGroupImage.height).where(ChatGroupImage.group_id.in_(group_ids)))
    return {group_id: (digest, width, height) for group_id, digest, width, height in rows}


async def image(db: AsyncSession, group_id: str) -> ChatGroupImage | None:
    return await db.get(ChatGroupImage, group_id)


async def last_messages(db: AsyncSession, group_ids: list[str]) -> dict[str, ChatGroupMessage]:
    if not group_ids:
        return {}
    newest = (select(ChatGroupMessage.group_id, func.max(ChatGroupMessage.seq).label("seq"))
              .where(ChatGroupMessage.group_id.in_(group_ids)).group_by(ChatGroupMessage.group_id).subquery())
    rows = await db.scalars(select(ChatGroupMessage).join(newest, and_(ChatGroupMessage.group_id == newest.c.group_id,
                                                                       ChatGroupMessage.seq == newest.c.seq)))
    return {row.group_id: row for row in rows}


async def unread_counts(db: AsyncSession, groups: list[ChatGroup]) -> dict[str, int]:
    """Replies newer than what the user has seen, per group."""
    if not groups:
        return {}
    unseen = or_(*(and_(ChatGroupMessage.group_id == group.id, ChatGroupMessage.seq > group.read_seq) for group in groups))
    rows = await db.execute(select(ChatGroupMessage.group_id, func.count()).where(unseen, ChatGroupMessage.sender != "user")
                            .group_by(ChatGroupMessage.group_id))
    return dict(rows.all())


async def message_by_turn(db: AsyncSession, group_id: str, turn_id: str) -> ChatGroupMessage | None:
    return await db.scalar(select(ChatGroupMessage).where(ChatGroupMessage.group_id == group_id,
                                                          ChatGroupMessage.turn_id == turn_id))


async def replies_to(db: AsyncSession, group_id: str, message_id: str) -> list[ChatGroupMessage]:
    rows = await db.scalars(select(ChatGroupMessage).where(ChatGroupMessage.group_id == group_id,
                                                           ChatGroupMessage.reply_to == message_id)
                            .order_by(ChatGroupMessage.seq))
    return list(rows)


async def page(db: AsyncSession, group_id: str, before: int | None, limit: int) -> list[ChatGroupMessage]:
    """Up to `limit` messages older than `before` (all if None), oldest first."""
    statement = select(ChatGroupMessage).where(ChatGroupMessage.group_id == group_id)
    if before is not None:
        statement = statement.where(ChatGroupMessage.seq < before)
    rows = await db.scalars(statement.order_by(ChatGroupMessage.seq.desc()).limit(limit))
    return list(rows)[::-1]


async def recent(db: AsyncSession, group_id: str, since: int, before: int, limit: int) -> list[ChatGroupMessage]:
    """The newest `limit` messages with since <= seq < before, oldest first."""
    rows = await db.scalars(select(ChatGroupMessage).where(ChatGroupMessage.group_id == group_id,
                                                           ChatGroupMessage.seq >= since, ChatGroupMessage.seq < before)
                            .order_by(ChatGroupMessage.seq.desc()).limit(limit))
    return list(rows)[::-1]


async def take_seqs(db: AsyncSession, group_id: str, count: int) -> int:
    """Reserve `count` message numbers for the group and return the first. Numbers never go back."""
    await db.execute(update(ChatGroup).where(ChatGroup.id == group_id)
                     .values(last_seq=ChatGroup.last_seq + count).execution_options(synchronize_session=False))
    last = await db.scalar(select(ChatGroup.last_seq).where(ChatGroup.id == group_id))
    return last - count + 1


async def acquire_lease(db: AsyncSession, user_id: str, group_id: str, turn_id: str, attempt: str,
                        now: datetime, until: datetime) -> bool:
    """Take the group's generation lease if nobody holds an unexpired one."""
    result = await db.execute(
        update(ChatGroup)
        .where(ChatGroup.id == group_id, ChatGroup.user_id == user_id, ChatGroup.status == ACTIVE,
               or_(ChatGroup.active_until.is_(None), ChatGroup.active_until <= now))
        .values(active_turn=turn_id, active_attempt=attempt, active_until=until)
        .execution_options(synchronize_session=False))
    return result.rowcount == 1


async def leases_held(db: AsyncSession, user_id: str, now: datetime) -> int:
    return await db.scalar(select(func.count()).select_from(ChatGroup)
                           .where(ChatGroup.user_id == user_id, ChatGroup.status == ACTIVE,
                                  ChatGroup.active_until.is_not(None), ChatGroup.active_until > now))


async def release_lease(db: AsyncSession, group_id: str, attempt: str) -> None:
    """Give the lease back, if this attempt still holds it."""
    await db.execute(update(ChatGroup).where(ChatGroup.id == group_id, ChatGroup.active_attempt == attempt)
                     .values(active_turn=None, active_attempt=None, active_until=None)
                     .execution_options(synchronize_session=False))


async def delete_messages(db: AsyncSession, group_id: str) -> None:
    # Replies first: they point to the user messages they answer.
    await db.execute(delete(ChatGroupMessage).where(ChatGroupMessage.group_id == group_id,
                                                    ChatGroupMessage.reply_to.is_not(None)))
    await db.execute(delete(ChatGroupMessage).where(ChatGroupMessage.group_id == group_id))


async def delete_memories(db: AsyncSession, group_id: str) -> None:
    await db.execute(delete(ChatGroupMemory).where(ChatGroupMemory.group_id == group_id))


async def delete_image(db: AsyncSession, group_id: str) -> None:
    await db.execute(delete(ChatGroupImage).where(ChatGroupImage.group_id == group_id))


async def delete_members(db: AsyncSession, group_id: str) -> None:
    await db.execute(delete(ChatGroupMember).where(ChatGroupMember.group_id == group_id))


async def delete_contents(db: AsyncSession, group_id: str) -> None:
    """Everything that belongs to a group, leaving the group row itself."""
    await delete_messages(db, group_id)
    await delete_memories(db, group_id)
    await delete_image(db, group_id)
    await delete_members(db, group_id)


async def memories(db: AsyncSession, group_id: str, now: datetime) -> list[ChatGroupMemory]:
    """The group's saved details that haven't expired, newest first. Expired ones are removed first."""
    await db.execute(delete(ChatGroupMemory).where(ChatGroupMemory.group_id == group_id, ChatGroupMemory.expires_at <= now))
    rows = await db.scalars(select(ChatGroupMemory).where(ChatGroupMemory.group_id == group_id)
                            .order_by(ChatGroupMemory.created_at.desc(), ChatGroupMemory.id))
    return list(rows)


async def delete_memory(db: AsyncSession, group_id: str, memory_id: str) -> bool:
    result = await db.execute(delete(ChatGroupMemory).where(ChatGroupMemory.group_id == group_id,
                                                            ChatGroupMemory.id == memory_id))
    return result.rowcount == 1


async def message_count(db: AsyncSession, group_id: str) -> int:
    return await db.scalar(select(func.count()).select_from(ChatGroupMessage).where(ChatGroupMessage.group_id == group_id))


async def prune(db: AsyncSession, group_id: str, keep: int) -> int:
    """Delete the oldest whole turns until at most `keep` messages remain, never a pending turn.

    Returns the highest message number removed, or 0. A turn is a user message with its replies, wherever
    the replies were numbered (a retried turn's replies can come after later messages), so no reply is
    left without its message.
    """
    excess = await message_count(db, group_id) - keep
    if excess <= 0:
        return 0
    window = (await db.execute(select(ChatGroupMessage.id, ChatGroupMessage.seq, ChatGroupMessage.reply_to,
                                      ChatGroupMessage.status)
                               .where(ChatGroupMessage.group_id == group_id)
                               .order_by(ChatGroupMessage.seq).limit(excess + 100))).all()
    asked = [message_id for message_id, _, reply_to, _ in window if reply_to is None]
    replies: dict[str, list[int]] = {}
    for reply_to, seq in await db.execute(select(ChatGroupMessage.reply_to, ChatGroupMessage.seq)
                                          .where(ChatGroupMessage.group_id == group_id,
                                                 ChatGroupMessage.reply_to.in_(asked))):
        replies.setdefault(reply_to, []).append(seq)
    removed, count, cutoff = [], 0, 0
    for message_id, seq, reply_to, status in window:
        if count >= excess or status == "pending":
            break
        if reply_to is not None:
            continue    # counted with the message it answers
        removed.append(message_id)
        count += 1 + len(replies.get(message_id, ()))
        cutoff = max(cutoff, seq, *replies.get(message_id, ()))
    if not removed:
        return 0
    await db.execute(delete(ChatGroupMessage).where(ChatGroupMessage.group_id == group_id,
                                                    ChatGroupMessage.reply_to.in_(removed)))
    await db.execute(delete(ChatGroupMessage).where(ChatGroupMessage.group_id == group_id,
                                                    ChatGroupMessage.id.in_(removed)))
    return cutoff
