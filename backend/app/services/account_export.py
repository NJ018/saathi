"""The account's server data as a download (S16; docs/SETTINGS_PRIVACY.md#exports-s15-s17).

Each category is read in pages so no request is unbounded; the browser fetches every page and builds the
file itself, so no export file is ever stored here. Only allowlisted fields leave: never token hashes,
codes, prompts, the inferred mood and intent notes kept with conversations, crisis flags, game engine state
(the player's own view of each match is used instead), request IDs or internal versions. Every query is
scoped to the signed-in account.
"""
import base64
from dataclasses import dataclass
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import memory
from app.graph import checkpoint_store
from app.db.models import (ChatGroup, ChatGroupImage, ChatGroupMember, ChatGroupMemory, ChatGroupMessage, DiaryEntry,
                           DiarySetting, GameMatch, MoodCheckin, MoodSetting, ProviderUsage, RelaxSession, RelaxStory,
                           UsageEvent, User)
from app.personas.registry import CHARACTERS
from app.repositories import conversations as conversation_repository
from app.services import conversations as conversation_context
from app.services import eligibility
from app.services import games as games_service
from app.services import memories as memories_service
from app.services import sessions as sessions_service

FORMAT = "saathi-server-export"
VERSION = 1
CATEGORIES = {
    "account": "Profile, sign-in sessions and the account's privacy choices",
    "saved_details": "Details companions saved, with who can use them",
    "diary": "Cloud journal entries (entries kept only on a device aren't here)",
    "moods": "Cloud mood check-ins and notes (check-ins kept only on a device aren't here)",
    "conversations": "The conversation context the server keeps for remembered chats: the latest snapshot of "
                     "each, which holds recent messages only. It is not your complete chat history",
    "groups": "Group chats: members, messages, saved group details and the group picture",
    "games": "Saved and finished matches as you see them",
    "relax": "Relax Together activity records and generated stories",
    "usage": "Usage records: companion, message length and time, and daily request counts",
}
PAGE = {"diary": 100, "moods": 500, "conversations": 10, "groups": 1, "games": 25, "relax": 200, "usage": 1000}
EXCLUDED = [
    "Sign-in tokens, their hashes and email codes",
    "Prompts and instructions given to the AI models",
    "Mood, intent and topic notes the server infers from conversations",
    "Whether a message looked like a crisis",
    "Game engine state, including any secret a companion is holding in an unfinished game",
    "Internal request IDs, versions and limits",
]
LIMITATIONS = [
    "Conversation context is the latest snapshot the server keeps for each remembered chat, not every message ever sent.",
    "Chats, diary entries, mood check-ins and Memory Lane records kept only in a browser are in that browser's device export.",
    "Copies held by service providers (Supabase for sign-in, Groq for replies) aren't included.",
    "Pages are read one after another, not as one snapshot: anything added, changed or deleted while the download "
    "runs may be missing, included, or appear in its newer form.",
    "A category listed under partial failures is incomplete: it holds only the pages that arrived.",
]


@dataclass
class Page:
    items: list
    next_cursor: str | None
    not_included: list | None = None


def stamp(value: datetime | date | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        value = value.replace(tzinfo=value.tzinfo or timezone.utc)
    return value.isoformat()


def keyset(statement, column, cursor: str | None, size: int):
    if cursor:
        statement = statement.where(column > cursor)
    return statement.order_by(column).limit(size)


def next_after(rows: list, size: int, key) -> str | None:
    return str(key(rows[-1])) if len(rows) == size else None


async def account(db: AsyncSession, user_id: str, email: str, current_hash: str) -> Page:
    user = await db.get(User, user_id)
    paused, _ = await memory.read_fence(db, user_id)
    diary = await db.get(DiarySetting, user_id)
    mood = await db.get(MoodSetting, user_id)
    sessions = await sessions_service.list_sessions(db, user_id, current_hash)
    return Page([{
        "email": email,
        "profile": None if user is None else {
            "preferred_name": user.name, "age": user.age, "gender": user.gender,
            "preferred_language": user.preferred_language or "english", "hindi_address": user.hindi_address or "neutral",
            "created_at": stamp(user.created_at)},
        "sessions": [{"id": view.id, "current": view.current, "client": view.client, "created_at": stamp(view.created_at),
                      "last_seen_at": stamp(view.last_seen_at), "expires_at": stamp(view.expires_at)} for view in sessions],
        "saved_details_paused": paused,
        "cloud_journal": {"on": bool(diary and diary.sync_enabled), "consented_at": stamp(diary.consented_at if diary else None)},
        "cloud_mood_history": {"on": bool(mood and mood.sync_enabled), "consented_at": stamp(mood.consented_at if mood else None)},
    }], None)


async def saved_details(db: AsyncSession, user_id: str) -> Page:
    exported = await memories_service.export(db, user_id)
    return Page([detail.model_dump(mode="json") for detail in exported.details], None,
                [count.model_dump(mode="json") for count in exported.not_included])


async def diary(db: AsyncSession, user_id: str, cursor: str | None) -> Page:
    rows = list(await db.scalars(keyset(select(DiaryEntry).where(
        DiaryEntry.user_id == user_id, DiaryEntry.deleted_at.is_(None)), DiaryEntry.id, cursor, PAGE["diary"])))
    return Page([{"id": row.client_id, "title": row.title or "", "body": row.body or "", "day": stamp(row.journal_date),
                  "mood": row.mood or "", "tags": list(row.tags or []), "created_at": stamp(row.created_at),
                  "updated_at": stamp(row.updated_at)} for row in rows], next_after(rows, PAGE["diary"], lambda row: row.id))


async def moods(db: AsyncSession, user_id: str, cursor: str | None) -> Page:
    rows = list(await db.scalars(keyset(select(MoodCheckin).where(
        MoodCheckin.user_id == user_id, MoodCheckin.deleted_at.is_(None)), MoodCheckin.id, cursor, PAGE["moods"])))
    return Page([{"id": row.client_id, "mood": row.mood, "intensity": row.intensity, "note": row.note or "",
                  "day": stamp(row.local_date), "recorded_at": stamp(row.recorded_at), "time_zone": row.time_zone,
                  "source": row.source, "created_at": stamp(row.created_at), "updated_at": stamp(row.updated_at)}
                 for row in rows], next_after(rows, PAGE["moods"], lambda row: row.id))


def text_of(message) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(part.get("text", "") for part in content if isinstance(part, dict))


async def conversation_threads(db: AsyncSession, graph, user_id: str, cursor: str | None) -> list[str]:
    """Thread IDs with a checkpoint that start with exactly this account's ID. Read only."""
    return await checkpoint_store.thread_ids(graph.checkpointer, f"{user_id}:", cursor or "", PAGE["conversations"],
                                             checkpoints_only=True)


async def conversations(db: AsyncSession, graph, user_id: str, cursor: str | None) -> Page:
    profile = await db.get(User, user_id)
    excluded = set(eligibility.excluded_history_keys(profile))
    companions = {character.history_key: character for character in CHARACTERS.values()}
    threads = await conversation_threads(db, graph, user_id, cursor)
    parsed = {thread_id: conversation_context.parse_for(user_id, thread_id) for thread_id in threads}
    registry = await conversation_repository.get_many(
        db, sorted({conversation.key for conversation in parsed.values() if conversation}), user_id)
    items, hidden = [], 0
    for thread_id in threads:
        conversation = parsed[thread_id]
        if conversation is None:
            continue                                    # not this account's thread after all
        row = registry.get(conversation.key)
        # Only the live generation: a deleted one (or an older one) may still be waiting to be purged.
        live = conversation.generation == 1 if row is None else (
            conversation.generation == row.generation and row.deleted_generation < row.generation)
        if not live:
            continue
        history_key, conversation_id = conversation.history_key, conversation.conversation_id
        if history_key in excluded:
            hidden += 1
            continue
        snapshot = await graph.aget_state({"configurable": {"thread_id": thread_id}})
        messages = [{"from": "you" if message.type == "human" else "companion", "text": text_of(message)}
                    for message in (snapshot.values or {}).get("messages", []) if message.type in {"human", "ai"}]
        items.append({"companion": companions[history_key].name, "history_key": history_key,
                      "conversation_id": conversation_id or None, "messages": messages})
    not_included = [{"reason": "adult_profile_required", "conversations": hidden}] if hidden else []
    return Page(items, threads[-1] if len(threads) == PAGE["conversations"] else None, not_included)


async def groups(db: AsyncSession, user_id: str, cursor: str | None) -> Page:
    rows = list(await db.scalars(keyset(select(ChatGroup).where(
        ChatGroup.user_id == user_id, ChatGroup.status == "active"), ChatGroup.id, cursor, PAGE["groups"])))
    items = []
    for group in rows:
        members = await db.scalars(select(ChatGroupMember).where(ChatGroupMember.group_id == group.id)
                                   .order_by(ChatGroupMember.position))
        messages = await db.scalars(select(ChatGroupMessage).where(ChatGroupMessage.group_id == group.id)
                                    .order_by(ChatGroupMessage.epoch, ChatGroupMessage.seq))
        details = await db.scalars(select(ChatGroupMemory).where(ChatGroupMemory.group_id == group.id)
                                   .order_by(ChatGroupMemory.created_at))
        image = await db.get(ChatGroupImage, group.id)
        items.append({
            "id": group.id, "name": group.name, "description": group.description, "icon": group.icon, "tone": group.tone,
            "created_at": stamp(group.created_at), "last_message_at": stamp(group.last_message_at),
            "members": [{"companion": member.companion, "joined_at": stamp(member.joined_at)} for member in members],
            "messages": [{"from": message.sender, "companion": message.companion, "text": message.text,
                          "created_at": stamp(message.created_at)} for message in messages],
            "saved_details": [{"kind": detail.kind, "content": detail.content, "created_at": stamp(detail.created_at),
                               "expires_at": stamp(detail.expires_at)} for detail in details],
            "picture": None if image is None else {"media_type": image.media_type, "width": image.width,
                                                   "height": image.height, "data_base64": base64.b64encode(image.data).decode()},
        })
    return Page(items, next_after(rows, PAGE["groups"], lambda row: row.id))


async def matches(db: AsyncSession, user_id: str, cursor: str | None) -> Page:
    rows = list(await db.scalars(keyset(select(GameMatch.id).where(GameMatch.user_id == user_id),
                                        GameMatch.id, cursor, PAGE["games"])))
    items = []
    for match_id in rows:
        view = games_service.to_view(await games_service.load(db, user_id, match_id))
        # Table talk allowances are never shown to players; versions and legal moves are internal.
        items.append(view.model_dump(mode="json", exclude={"replayed", "chat", "version", "legal_moves"}))
    return Page(items, next_after(rows, PAGE["games"], lambda row: row))


async def relax(db: AsyncSession, user_id: str, cursor: str | None) -> Page:
    rows = list(await db.scalars(keyset(select(RelaxSession).where(RelaxSession.user_id == user_id),
                                        RelaxSession.id, cursor, PAGE["relax"])))
    items = [{"type": "session", "id": row.id, "activity": row.activity, "environment": row.environment,
              "companion": row.companion, "language": row.language, "status": row.status, "finished": row.finished,
              "settings": row.config, "elapsed_ms": row.elapsed_ms, "started_at": stamp(row.started_at),
              "completed_at": stamp(row.completed_at), "created_at": stamp(row.created_at)} for row in rows]
    if not cursor:
        stories = await db.scalars(select(RelaxStory).where(RelaxStory.user_id == user_id).order_by(RelaxStory.created_at))
        items += [{"type": "story", "id": story.id, "status": story.status, "language": story.language, "theme": story.theme,
                   "ages": story.ages, "title": story.title, "paragraphs": story.paragraphs,
                   "created_at": stamp(story.created_at), "expires_at": stamp(story.expires_at)} for story in stories]
    return Page(items, next_after(rows, PAGE["relax"], lambda row: row.id))


async def usage(db: AsyncSession, user_id: str, cursor: str | None) -> Page:
    rows = list(await db.scalars(keyset(select(UsageEvent).where(UsageEvent.user_id == user_id),
                                        UsageEvent.id, int(cursor) if cursor else None, PAGE["usage"])))
    items = [{"type": "message", "companion": row.persona, "message_chars": row.message_chars,
              "created_at": stamp(row.created_at)} for row in rows]
    if not cursor:
        counts = await db.scalars(select(ProviderUsage).where(ProviderUsage.user_id == user_id)
                                  .order_by(ProviderUsage.usage_date, ProviderUsage.provider, ProviderUsage.metric))
        items += [{"type": "daily_count", "day": stamp(count.usage_date), "provider": count.provider,
                   "metric": count.metric, "quantity": count.quantity} for count in counts]
    return Page(items, next_after(rows, PAGE["usage"], lambda row: row.id))


async def page(db: AsyncSession, graph, category: str, user_id: str, email: str, current_hash: str,
               cursor: str | None) -> Page:
    if category == "account":
        return await account(db, user_id, email, current_hash)
    if category == "saved_details":
        return await saved_details(db, user_id)
    if category == "conversations":
        return await conversations(db, graph, user_id, cursor)
    readers = {"diary": diary, "moods": moods, "groups": groups, "games": matches, "relax": relax, "usage": usage}
    return await readers[category](db, user_id, cursor)
