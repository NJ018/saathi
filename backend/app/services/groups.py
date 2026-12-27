"""Group Chats rooms: presets, creation, edits, members, pictures, reading, clearing and deletion.

Conversations themselves (a message and the companions' replies) are in app.services.group_chat. Every
function takes the signed-in account's ID and starts from a group that account owns; another account's
group answers 404. Nothing here calls a model.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.db.models import ChatGroup, ChatGroupImage, ChatGroupMember, ChatGroupMessage, User, utcnow
from app.personas.registry import CHARACTERS
from app.repositories import groups as repository
from app.schemas.groups import (ClearIn, GroupCreate, GroupOut, GroupSettings, GroupUpdate, ImageOut, LastMessage,
                                MemberOut, MembersUpdate, MemoryOut, MessageOut, MessagePage)
from app.services import eligibility, group_images

PREVIEW_CHARS = 120


@dataclass(frozen=True)
class Preset:
    template: str
    name: str
    description: str
    icon: str
    tone: str
    members: tuple[str, ...]
    purpose: str            # what the room is for, as the companions are told


PRESETS = (
    Preset("family", "Family Room", "A little catch-up after a long day.", "home", "peach",
           ("maa", "papa", "arjun", "ananya"),
           "family conversation: everyday news, emotional support and friendly banter"),
    Preset("friends", "Best Friends", "Small stories and big feelings.", "heart", "lilac", ("aarav", "meera"),
           "casual conversation between friends: humour, advice and honest talk"),
    Preset("career", "Career Guidance", "Think through your next step.", "briefcase", "sage", ("arjun", "kabir"),
           "careers and study: decisions, practical advice and motivation"),
    Preset("weekend", "Weekend Hangout", "Make low-key plans with your picks.", "sun", "honey",
           ("aarav", "meera", "ananya"), "relaxed weekend chat and low-key plans"),
)
PRESET = {preset.template: preset for preset in PRESETS}
CUSTOM_ICON, CUSTOM_TONE = "people", "lilac"


def as_utc(moment: datetime | None) -> datetime | None:
    """SQLite gives timestamps back without a zone; every stored time is UTC."""
    return moment.replace(tzinfo=timezone.utc) if moment and moment.tzinfo is None else moment


def purpose(group: ChatGroup) -> str:
    preset = PRESET.get(group.template or "")
    return preset.purpose if preset else (group.description or "whatever the user brings up")


# --- Who may be in a group -------------------------------------------------------------

async def profile_of(db: AsyncSession, user_id: str) -> User | None:
    return await db.get(User, user_id)


def available(key: str, profile: User | None) -> bool:
    """Whether the account may talk to this companion now (the Partner 18+ rule)."""
    character = CHARACTERS.get(key)
    return character is not None and (not character.category.adults_only or eligibility.is_adult(profile))


def check_members(keys: list[str], profile: User | None, *, kept: frozenset[str] = frozenset()) -> list[str]:
    """The member list as given, once it is allowed. Companions already in the group (`kept`) may stay
    even if the account can no longer talk to them; anyone added must be allowed now."""
    if len(set(keys)) != len(keys):
        raise AppError("Each companion can be in a group once.", code="duplicate_companion", status_code=422)
    unknown = [key for key in keys if key not in CHARACTERS]
    if unknown:
        raise AppError("Choose companions from your JoySide AI roster.", code="invalid_members", status_code=422)
    if len(keys) < settings.group_chat_min_companions:
        raise AppError(f"A group needs at least {settings.group_chat_min_companions} companions.",
                       code="too_few_companions", status_code=422)
    if len(keys) > settings.group_chat_max_companions:
        raise AppError(f"A group can have up to {settings.group_chat_max_companions} companions.",
                       code="too_many_companions", status_code=422)
    if sum(CHARACTERS[key].category.adults_only for key in keys) > 1:
        raise AppError("A group can include one Partner companion.", code="one_partner", status_code=422)
    for key in keys:
        if key not in kept:
            eligibility.ensure_eligible(CHARACTERS[key], profile)
    return keys


# --- Views -------------------------------------------------------------------------------

def lease_active(group: ChatGroup, now: datetime | None = None) -> bool:
    return bool(group.active_attempt and group.active_until and as_utc(group.active_until) > (now or utcnow()))


def message_out(message: ChatGroupMessage, group: ChatGroup, now: datetime | None = None) -> MessageOut:
    status, failure = message.status, message.failure
    if status == "pending" and not (group.active_turn == message.turn_id and lease_active(group, now)):
        # Its generation ended without saving (the server stopped, or the lease ran out): it can be retried.
        status, failure = "failed", "interrupted"
    mentions = message.mentions or {}
    return MessageOut(id=message.id, seq=message.seq, sender=message.sender, companion=message.companion,
                      text=message.text, mentions=mentions.get("mentioned", []), not_asked=mentions.get("not_asked", []),
                      turn_id=message.turn_id, reply_to=message.reply_to, status=status, failure=failure,
                      crisis=message.crisis, created_at=as_utc(message.created_at))


def can_send(members: list[ChatGroupMember], profile: User | None) -> bool:
    return sum(available(member.companion, profile) for member in members) >= settings.group_chat_min_companions


def group_out(group: ChatGroup, members: list[ChatGroupMember], profile: User | None, *,
              picture: tuple[str, int, int] | None = None, last: ChatGroupMessage | None = None, unread: int = 0,
              replayed: bool = False) -> GroupOut:
    now = utcnow()
    return GroupOut(
        id=group.id, template=group.template, name=group.name, description=group.description, icon=group.icon,
        tone=group.tone, image=ImageOut(digest=picture[0], width=picture[1], height=picture[2]) if picture else None,
        members=[MemberOut(companion=member.companion, position=member.position,
                           available=available(member.companion, profile), sees_from_seq=member.context_from_seq,
                           joined_at=as_utc(member.joined_at)) for member in members],
        settings=GroupSettings(**{**GroupSettings().model_dump(), **(group.settings or {})}),
        revision=group.revision, epoch=group.epoch, last_seq=group.last_seq, read_seq=group.read_seq, unread=unread,
        generating=lease_active(group, now), can_send=can_send(members, profile),
        last_message=LastMessage(sender=last.sender, companion=last.companion, text=preview(last.text),
                                 crisis=last.crisis, created_at=as_utc(last.created_at)) if last else None,
        last_message_at=as_utc(group.last_message_at), history_limit=settings.group_chat_stored_messages,
        created_at=as_utc(group.created_at), updated_at=as_utc(group.updated_at), replayed=replayed)


def preview(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= PREVIEW_CHARS else text[:PREVIEW_CHARS - 1].rstrip() + "…"


async def describe(db: AsyncSession, group: ChatGroup, profile: User | None, *, replayed: bool = False) -> GroupOut:
    found = await repository.members(db, [group.id])
    pictures = await repository.image_details(db, [group.id])
    last = await repository.last_messages(db, [group.id])
    unread = await repository.unread_counts(db, [group])
    return group_out(group, found[group.id], profile, picture=pictures.get(group.id), last=last.get(group.id),
                     unread=unread.get(group.id, 0), replayed=replayed)


async def owned(db: AsyncSession, user_id: str, group_id: str) -> ChatGroup:
    group = await repository.get_group(db, user_id, group_id)
    if group is None:
        raise NotFoundError("This group doesn't exist.")
    return group


# --- Rooms ---------------------------------------------------------------------------------

def new_group(user_id: str, *, name: str, description: str, icon: str, tone: str, template: str | None = None,
              request_id: str | None = None, now: datetime | None = None) -> ChatGroup:
    now = now or utcnow()
    return ChatGroup(id=str(uuid4()), user_id=user_id, template=template, status=repository.ACTIVE, name=name,
                     description=description, icon=icon, tone=tone, settings=GroupSettings().model_dump(),
                     revision=1, epoch=1, last_seq=0, read_seq=0, pruned_seq=0, request_id=request_id,
                     created_at=now, updated_at=now)


def add_members(db: AsyncSession, group: ChatGroup, keys: list[str]) -> None:
    for position, key in enumerate(keys):
        db.add(ChatGroupMember(group_id=group.id, companion=key, position=position, context_from_seq=0,
                               joined_at=group.created_at))


async def ensure_presets(db: AsyncSession, user_id: str) -> None:
    """Create the four preset rooms the first time, and never again: a deleted one leaves a marker."""
    missing = [preset for preset in PRESETS if preset.template not in await repository.templates(db, user_id)]
    if not missing:
        return
    now = utcnow()
    try:
        for preset in missing:
            # A millisecond apart, in reverse, so the list (newest first) shows them in PRESETS order.
            group = new_group(user_id, name=preset.name, description=preset.description, icon=preset.icon,
                              tone=preset.tone, template=preset.template,
                              now=now - timedelta(milliseconds=PRESETS.index(preset)))
            db.add(group)
            await db.flush()    # the group row before its members, for the foreign key
            add_members(db, group, list(preset.members))
        await db.commit()
    except IntegrityError:
        await db.rollback()     # another request created them at the same moment


async def list_groups(db: AsyncSession, user_id: str, *, presets: bool = True) -> list[GroupOut]:
    if presets:
        await ensure_presets(db, user_id)
    profile = await profile_of(db, user_id)
    rows = await repository.active_groups(db, user_id)
    ids = [group.id for group in rows]
    found, pictures = await repository.members(db, ids), await repository.image_details(db, ids)
    last, unread = await repository.last_messages(db, ids), await repository.unread_counts(db, rows)
    return [group_out(group, found[group.id], profile, picture=pictures.get(group.id), last=last.get(group.id),
                      unread=unread.get(group.id, 0)) for group in rows]


async def create_group(db: AsyncSession, user_id: str, body: GroupCreate) -> GroupOut:
    if earlier := await repository.by_request(db, user_id, body.request_id):
        if earlier.status != repository.ACTIVE:
            raise NotFoundError("This group doesn't exist.")
        return await describe(db, earlier, await profile_of(db, user_id), replayed=True)
    await ensure_presets(db, user_id)
    profile = await profile_of(db, user_id)
    keys = check_members(body.members, profile)
    await repository.lock_account(db, user_id)
    group = new_group(user_id, name=body.name, description=body.description, icon=CUSTOM_ICON, tone=CUSTOM_TONE,
                      request_id=body.request_id)
    db.add(group)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()     # the same request, a moment earlier
        if earlier := await repository.by_request(db, user_id, body.request_id):
            return await describe(db, earlier, profile, replayed=True)
        raise
    # Counted after the insert, inside the same transaction, so two requests at once can't both get in.
    if await repository.count_active(db, user_id) > settings.group_chat_max_groups:
        await db.rollback()
        raise ConflictError(f"You can have up to {settings.group_chat_max_groups} groups. Delete one to make another.",
                            code="group_limit")
    add_members(db, group, keys)
    await db.commit()
    return await describe(db, group, profile)


async def read_group(db: AsyncSession, user_id: str, group_id: str) -> GroupOut:
    return await describe(db, await owned(db, user_id, group_id), await profile_of(db, user_id))


async def conflict(db: AsyncSession, group: ChatGroup, profile: User | None) -> ConflictError:
    latest = await describe(db, group, profile)
    return ConflictError("This group changed in another tab. Here is the latest.", code="version_conflict",
                         extra={"group": latest.model_dump(mode="json")})


async def expect_revision(db: AsyncSession, group: ChatGroup, revision: int, profile: User | None) -> None:
    if group.revision != revision:
        raise await conflict(db, group, profile)


async def invalidate_generation(db: AsyncSession, group: ChatGroup, reason: str) -> None:
    """Stop the generation in progress, if any, from saving: its context no longer holds. Its message is
    marked failed so the user can send it again."""
    if not group.active_attempt:
        return
    pending = await repository.message_by_turn(db, group.id, group.active_turn) if group.active_turn else None
    if pending is not None and pending.status == "pending" and pending.attempt == group.active_attempt:
        pending.status, pending.failure = "failed", reason
    group.active_turn = group.active_attempt = group.active_until = None


async def update_group(db: AsyncSession, user_id: str, group_id: str, body: GroupUpdate) -> GroupOut:
    group = await owned(db, user_id, group_id)
    profile = await profile_of(db, user_id)
    await expect_revision(db, group, body.revision, profile)
    if body.name is not None:
        group.name = body.name
    if body.description is not None:
        group.description = body.description
    if body.settings is not None:
        current = GroupSettings(**{**GroupSettings().model_dump(), **(group.settings or {})})
        changes = body.settings.model_dump(exclude_none=True)
        updated = current.model_copy(update=changes)
        if (updated.use_history, updated.remember_details) != (current.use_history, current.remember_details):
            await invalidate_generation(db, group, "settings_changed")
        group.settings = updated.model_dump()
    group.revision += 1
    group.updated_at = utcnow()
    await db.commit()
    return await describe(db, group, profile)


async def update_members(db: AsyncSession, user_id: str, group_id: str, body: MembersUpdate) -> GroupOut:
    group = await owned(db, user_id, group_id)
    profile = await profile_of(db, user_id)
    await expect_revision(db, group, body.revision, profile)
    current = {member.companion: member for member in (await repository.members(db, [group.id]))[group.id]}
    keys = check_members(body.members, profile, kept=frozenset(current))
    shared = set(body.share_history)
    if shared - (set(keys) - set(current)):
        raise AppError("Earlier messages can be shared only with companions being added.", code="invalid_members",
                       status_code=422)
    if set(current) != set(keys):
        await invalidate_generation(db, group, "members_changed")
    now = utcnow()
    for key, member in current.items():
        if key not in keys:
            await db.delete(member)
    await db.flush()
    for position, key in enumerate(keys):
        if key in current:
            current[key].position = position
        else:
            # A companion added now sees only what is said from here on, unless the user shares the rest.
            db.add(ChatGroupMember(group_id=group.id, companion=key, position=position,
                                   context_from_seq=0 if key in shared else group.last_seq + 1, joined_at=now))
    group.revision += 1
    group.updated_at = now
    await db.commit()
    return await describe(db, group, profile)


async def set_image(db: AsyncSession, user_id: str, group_id: str, data: bytes, revision: int) -> GroupOut:
    group = await owned(db, user_id, group_id)
    profile = await profile_of(db, user_id)
    await expect_revision(db, group, revision, profile)
    picture = group_images.prepare(data)
    await repository.delete_image(db, group.id)
    db.add(ChatGroupImage(group_id=group.id, media_type=picture.media_type, width=picture.width, height=picture.height,
                          size=len(picture.data), digest=picture.digest, data=picture.data, created_at=utcnow()))
    group.revision += 1
    group.updated_at = utcnow()
    await db.commit()
    return await describe(db, group, profile)


async def remove_image(db: AsyncSession, user_id: str, group_id: str, revision: int) -> GroupOut:
    group = await owned(db, user_id, group_id)
    profile = await profile_of(db, user_id)
    await expect_revision(db, group, revision, profile)
    await repository.delete_image(db, group.id)
    group.revision += 1
    group.updated_at = utcnow()
    await db.commit()
    return await describe(db, group, profile)


async def read_image(db: AsyncSession, user_id: str, group_id: str) -> ChatGroupImage:
    group = await owned(db, user_id, group_id)
    picture = await repository.image(db, group.id)
    if picture is None:
        raise NotFoundError("This group has no picture.")
    return picture


async def mark_read(db: AsyncSession, user_id: str, group_id: str, seq: int) -> GroupOut:
    group = await owned(db, user_id, group_id)
    group.read_seq = max(group.read_seq, min(seq, group.last_seq))
    await db.commit()
    return await describe(db, group, await profile_of(db, user_id))


async def clear(db: AsyncSession, user_id: str, group_id: str, body: ClearIn) -> GroupOut:
    """Forget the conversation, the saved details or both. A clear starts a new epoch, so nothing from
    before it, including a reply still being written, can come back."""
    group = await owned(db, user_id, group_id)
    if body.conversation:
        await invalidate_generation(db, group, "conversation_cleared")
        await repository.delete_messages(db, group.id)
        group.epoch += 1
        group.read_seq = group.last_seq
        group.last_message_at = None
    if body.memories:
        # A reply being written may have been given these details; it mustn't bring them back.
        await invalidate_generation(db, group, "memories_cleared")
        await repository.delete_memories(db, group.id)
    group.updated_at = utcnow()
    await db.commit()
    return await describe(db, group, await profile_of(db, user_id))


async def delete_group(db: AsyncSession, user_id: str, group_id: str) -> None:
    """Delete a group and everything in it. A preset room leaves only a marker saying it was deleted."""
    group = await owned(db, user_id, group_id)
    await repository.delete_contents(db, group.id)
    preset = PRESET.get(group.template or "")
    if preset is None:
        await db.delete(group)
    else:
        group.status = repository.DELETED
        group.name, group.description, group.icon, group.tone = preset.name, "", preset.icon, preset.tone
        group.settings = {}
        group.request_id = group.last_message_at = None
        group.active_turn = group.active_attempt = group.active_until = None
        group.epoch += 1
        group.updated_at = utcnow()
    await db.commit()


# --- Reading the conversation and saved details ------------------------------------------------

def cursor_before(cursor: str | None) -> int | None:
    if cursor is None:
        return None
    if not cursor.isdigit() or len(cursor) > 12:
        raise AppError("This page link is no longer valid. Reload the conversation.", code="invalid_cursor")
    return int(cursor)


async def list_messages(db: AsyncSession, user_id: str, group_id: str, cursor: str | None, limit: int) -> MessagePage:
    group = await owned(db, user_id, group_id)
    rows = await repository.page(db, group.id, cursor_before(cursor), limit + 1)
    older = len(rows) > limit
    rows = rows[1:] if older else rows
    now = utcnow()
    return MessagePage(items=[message_out(row, group, now) for row in rows],
                       next_cursor=str(rows[0].seq) if older and rows else None, epoch=group.epoch)


async def list_memories(db: AsyncSession, user_id: str, group_id: str) -> list[MemoryOut]:
    group = await owned(db, user_id, group_id)
    rows = await repository.memories(db, group.id, utcnow())
    await db.commit()
    return [MemoryOut(id=row.id, kind=row.kind, content=row.content, source_seq=row.source_seq,
                      created_at=as_utc(row.created_at), expires_at=as_utc(row.expires_at)) for row in rows]


async def delete_memory(db: AsyncSession, user_id: str, group_id: str, memory_id: str) -> None:
    group = await owned(db, user_id, group_id)
    if not await repository.delete_memory(db, group.id, memory_id):
        raise NotFoundError("This saved detail doesn't exist.")
    await invalidate_generation(db, group, "memories_cleared")
    await db.commit()
