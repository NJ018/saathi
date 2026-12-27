"""Remembered conversations: generations, write fencing and server-context deletion
(docs/SETTINGS_PRIVACY.md#conversation-generations).

Each remembered conversation has a row in `conversation_threads`, keyed by the thread ID conversations have
always used. Its checkpoints live under one ID per generation: generation 1 keeps that thread ID, so every
existing conversation is unchanged, and generation g >= 2 uses `<account>:~<g>:<history key>[:<conversation>]`.
Only a registered history key may follow the account in a generation-1 ID, so no conversation ID a client
chooses can produce a `~` ID.

* A turn names the generation it continues (`context_generation`; none means 1, as older clients send). The
  server refuses a deleted conversation (`conversation_deleted`) and a generation that isn't the live one
  (`conversation_outdated`), before it reads any stored message, so a retry can't replay a deleted turn.
* Every checkpoint and pending write runs inside a transaction that first locks the conversation's row for
  that generation, provided it isn't deleted (app.graph.fenced_saver). Deleting sets `deleted_generation`,
  which waits for a write in progress and refuses every later one, on any worker. The details a finished turn
  saves are fenced the same way.
* A deleted conversation stays deleted. Only `restart`, which the browser calls when the user chooses to
  start again, opens generation `deleted_generation + 1`; nothing creates one on its own.
* Purging removes each deleted generation through the saver's `adelete_thread` and counts the store's
  tables before recording it; anything left is retried by the deletion worker.

Saved details (Memory Lane) aren't part of a conversation's context and keep their own deletion controls.
"""
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass

from app.core.errors import AppError, NotFoundError
from app.core.logging import log_event
from app.db import fence, session as database
from app.db.models import utcnow
from app.graph import checkpoint_store as store
from app.personas.registry import CHARACTERS
from app.repositories import conversations as repository
from app.services import sessions, turns

logger = logging.getLogger(__name__)

HISTORY_KEYS = frozenset(character.history_key for character in CHARACTERS.values())
THREAD_KEY = "saathi_thread"
GENERATION_KEY = "saathi_generation"
BATCH = 500


class ConversationDeleted(AppError):
    status_code = 409
    code = "conversation_deleted"
    detail = "This conversation’s saved context was deleted. Start again to keep talking."


class ConversationOutdated(AppError):
    status_code = 409
    code = "conversation_outdated"
    detail = "This conversation changed in another tab or on another device. Reload JoySide AI to continue."


class UnfencedCheckpoint(RuntimeError):
    """A checkpoint write that doesn't name a live conversation of the fenced account. Never written."""


def checkpoint_id(user_id: str, history_key: str, conversation_id: str, generation: int) -> str:
    if generation == 1:
        return turns.thread_id_for(user_id, history_key, conversation_id)
    tail = f":{conversation_id}" if conversation_id else ""
    return f"{user_id}:~{generation}:{history_key}{tail}"


@dataclass(frozen=True)
class Conversation:
    user_id: str
    history_key: str
    conversation_id: str
    generation: int

    @property
    def key(self) -> str:
        return turns.thread_id_for(self.user_id, self.history_key, self.conversation_id)

    @property
    def checkpoint_id(self) -> str:
        return checkpoint_id(self.user_id, self.history_key, self.conversation_id, self.generation)

    def configurable(self) -> dict:
        # Kept in checkpoint metadata too, so nothing here may be more than the thread ID already says.
        return {"thread_id": self.checkpoint_id, THREAD_KEY: self.key, GENERATION_KEY: self.generation}


def from_key(user_id: str, key: str, generation: int) -> Conversation | None:
    if not key.startswith(f"{user_id}:"):
        return None
    history_key, _, conversation_id = key[len(user_id) + 1:].partition(":")
    if history_key not in HISTORY_KEYS:
        return None
    return Conversation(user_id, history_key, conversation_id, generation)


def parse_for(user_id: str, thread_id: str) -> Conversation | None:
    """The conversation and generation a checkpoint thread ID of this account belongs to, or None."""
    prefix = f"{user_id}:"
    if not thread_id.startswith(prefix):
        return None
    rest, generation = thread_id[len(prefix):], 1
    if rest.startswith("~"):
        number, _, rest = rest[1:].partition(":")
        if not number.isdigit() or int(number) < 2 or str(int(number)) != number:
            return None
        generation = int(number)
    history_key, _, conversation_id = rest.partition(":")
    if history_key not in HISTORY_KEYS:
        return None
    return Conversation(user_id, history_key, conversation_id, generation)


def parse_any(thread_id: str) -> Conversation | None:
    """For adoption, where the account isn't known: the account ends at the first segment that is a history
    key, or a generation mark followed by one. Account IDs (`supabase:<uuid>`) contain neither."""
    segments = thread_id.split(":")
    for index in range(1, len(segments)):
        segment = segments[index]
        if segment in HISTORY_KEYS or (segment.startswith("~") and index + 1 < len(segments)
                                       and segments[index + 1] in HISTORY_KEYS):
            return parse_for(":".join(segments[:index]), thread_id)
    return None


# --- Turns ---------------------------------------------------------------------------------------------------

async def open_turn(user_id: str, history_key: str, conversation_id: str, client_generation: int | None) -> Conversation:
    """The live generation of a remembered conversation, if the client's matches it. Registers new ones."""
    now = utcnow()
    key = turns.thread_id_for(user_id, history_key, conversation_id)
    async with database.SessionLocal() as db:
        await repository.ensure(db, key, user_id, history_key, now)
        row = await repository.get(db, key, user_id)
        await db.commit()
    if row is None:
        raise ConversationDeleted()
    if row.deleted_generation >= row.generation:
        raise ConversationDeleted(extra={"context_generation": row.generation})
    if (client_generation or 1) != row.generation:
        raise ConversationOutdated(extra={"context_generation": row.generation})
    return Conversation(user_id, history_key, conversation_id, row.generation)


async def still_live(db, conversation: Conversation) -> bool:
    """Lock the conversation's row in the caller's transaction if its generation is still live."""
    return await repository.hold(db, conversation.key, conversation.user_id, conversation.generation, utcnow())


@asynccontextmanager
async def fenced_write(config: dict):
    """Around one checkpoint or pending write: only for the fenced account's live generation, with the
    conversation's row locked until the write is done."""
    configurable = config.get("configurable") or {}
    key, generation = configurable.get(THREAD_KEY), configurable.get(GENERATION_KEY)
    state = fence.current()
    if (not isinstance(state, fence.Scope) or not isinstance(key, str) or isinstance(generation, bool)
            or not isinstance(generation, int)):
        raise UnfencedCheckpoint("checkpoint write outside a fenced conversation")
    conversation = from_key(state.account_id, key, generation)
    if conversation is None or conversation.checkpoint_id != configurable.get("thread_id"):
        raise UnfencedCheckpoint("checkpoint write for a thread this account doesn't own")
    async with database.SessionLocal() as db:
        if not await still_live(db, conversation):
            raise ConversationDeleted()
        if db.get_bind().dialect.name == "sqlite":
            # This transaction holds SQLite's write lock now (the UPDATE above), so the check is current.
            await db.run_sync(lambda sync: fence.check_marker(sync.connection(), state.account_id))
        yield
        await db.commit()


async def restart(user_id: str, history_key: str, conversation_id: str) -> int:
    """Start again in a deleted conversation: the next generation, empty. The user's explicit choice."""
    key = turns.thread_id_for(user_id, history_key, conversation_id)
    async with database.SessionLocal() as db:
        generation = await repository.restart(db, key, user_id, utcnow())
        row = None if generation is not None else await repository.get(db, key, user_id)
        await db.commit()
    if generation is not None:
        log_event(logger, "conversation_restarted", generation=generation)
        return generation
    if row is None:
        raise NotFoundError("That conversation has no saved context on the server.")
    raise AppError("This conversation wasn’t deleted, so it can carry on as it is.", code="conversation_active",
                   status_code=409, extra={"context_generation": row.generation})


# --- Deleting ------------------------------------------------------------------------------------------------

CONFIRM = "conversations"


async def require_confirmation(user_id: str, session_hash: str | None) -> None:
    """Deleting server context needs a recent email-code confirmation on this session (S11), reusable for its
    ten minutes so several companions can be deleted in turn. The read is committed before refusing, so an
    account being deleted gets the fence's own answer (app.db.fence) rather than a request for a code."""
    async with database.SessionLocal() as db:
        allowed = await sessions.has_recent(db, session_hash, user_id, CONFIRM)
        await db.commit()
    if not allowed:
        raise sessions.recent_required(CONFIRM)


@dataclass(frozen=True)
class Deleted:
    conversations: int
    pending: int


async def discover(saver, user_id: str, history_key: str | None = None) -> int:
    """Register every checkpoint thread of the account that the registry doesn't know yet (threads from before
    0010, if adoption hasn't seen them). Exact prefix; nothing is deleted. The number found."""
    found, after, prefix = 0, "", f"{user_id}:"
    while ids := await store.thread_ids(saver, prefix, after, BATCH):
        parsed = [conversation for conversation in map(lambda tid: parse_for(user_id, tid), ids)
                  if conversation and (history_key is None or conversation.history_key == history_key)]
        if parsed:
            now = utcnow()
            async with database.SessionLocal() as db:
                for conversation in parsed:
                    await repository.ensure(db, conversation.key, user_id, conversation.history_key, now,
                                            generation=conversation.generation)
                    if conversation.generation > 1:
                        await repository.raise_generation(db, conversation.key, user_id, conversation.generation)
                await db.commit()
            found += len(parsed)
        after = ids[-1]
    return found


async def delete(saver, user_id: str, *, history_key: str | None = None, conversation_id: str | None = None) -> Deleted:
    """Delete server context: one conversation (`history_key` and `conversation_id`), a companion's
    (`history_key`) or the whole account's. The context is unreadable and unwritable once this commits;
    purging the checkpoints follows."""
    await discover(saver, user_id, history_key)
    now = utcnow()
    async with database.SessionLocal() as db:
        if conversation_id is not None:
            key = turns.thread_id_for(user_id, history_key, conversation_id)
            await repository.ensure(db, key, user_id, history_key, now)
            keys = await repository.mark_deleted(db, user_id, now, key=key)
        else:
            keys = await repository.mark_deleted(db, user_id, now, history_key=history_key)
        await db.commit()
    log_event(logger, "conversation_context_deleted", conversations=len(keys),
              scope="conversation" if conversation_id is not None else "companion" if history_key else "account")
    pending = await purge_pending(saver, user_id=user_id, history_key=history_key)
    return Deleted(len(keys), pending)


async def purge(saver, row) -> bool:
    """Remove every deleted, unpurged generation of one conversation from the checkpoint store and record it
    once the store's tables have none left. False if anything is left (the worker tries again)."""
    conversation = from_key(row.user_id, row.thread_key, row.deleted_generation)
    if conversation is None:
        return False
    ids = [checkpoint_id(row.user_id, conversation.history_key, conversation.conversation_id, generation)
           for generation in range(row.purged_generation + 1, row.deleted_generation + 1)]
    for thread_id in ids:
        await saver.adelete_thread(thread_id)
    if await store.count_threads(saver, ids):
        log_event(logger, "conversation_purge_incomplete", level=logging.WARNING)
        return False
    async with database.SessionLocal() as db:
        await repository.set_purged(db, row.thread_key, row.user_id, row.deleted_generation, utcnow())
        await db.commit()
    return True


async def purge_pending(saver, *, user_id: str | None = None, history_key: str | None = None, limit: int = BATCH) -> int:
    """Purge deleted conversations still holding checkpoints. How many are still pending afterwards."""
    async with database.SessionLocal() as db:
        rows = await repository.unpurged(db, limit, user_id=user_id, history_key=history_key)
        await db.commit()
    pending = 0
    for row in rows:
        try:
            done = await purge(saver, row)
        except fence.AccountDeleting:
            done = True                 # the account's own deletion purges everything
        except Exception as error:
            log_event(logger, "conversation_purge_failed", level=logging.WARNING, reason=type(error).__name__)
            done = False
        pending += not done
    return pending


async def purge_all_pending(saver) -> int:
    """For the worker: every account's unpurged conversations, each under its own account's fence."""
    with fence.lifted():
        async with database.SessionLocal() as db:
            rows = await repository.unpurged(db, BATCH)
            await db.commit()
    pending = 0
    for row in rows:
        with fence.account(row.user_id):
            try:
                pending += not await purge(saver, row)
            except fence.AccountDeleting:
                pass
            except Exception as error:
                log_event(logger, "conversation_purge_failed", level=logging.WARNING, reason=type(error).__name__)
                pending += 1
    return pending


async def summary(user_id: str) -> dict[str, int]:
    async with database.SessionLocal() as db:
        counts = await repository.live_counts(db, user_id)
        await db.commit()
    return counts


# --- Adoption ------------------------------------------------------------------------------------------------

async def adopt(saver) -> dict[str, int]:
    """At startup: register checkpoint threads from before the registry existed, as generation 1 (or the
    generation their ID names). Only inserts rows, never deletes a checkpoint. Each account's rows are written
    under that account's fence, so an account being deleted (on this worker or another) gets none. Threads
    that don't parse are counted and left alone."""
    adopted = skipped = unparsed = 0
    after = ""
    while ids := await store.thread_ids(saver, "", after, BATCH):
        by_account: dict[str, list[Conversation]] = {}
        for thread_id in ids:
            conversation = parse_any(thread_id)
            if conversation is None:
                unparsed += 1
            else:
                by_account.setdefault(conversation.user_id, []).append(conversation)
        now = utcnow()
        for user_id, found in by_account.items():
            try:
                with fence.account(user_id):
                    async with database.SessionLocal() as db:
                        known = await repository.get_many(db, sorted({item.key for item in found}), user_id)
                        for conversation in found:
                            row = known.get(conversation.key)
                            if row is None:
                                await repository.ensure(db, conversation.key, user_id, conversation.history_key,
                                                        now, generation=conversation.generation)
                                adopted += 1
                            if conversation.generation > 1 and (row is None or row.generation < conversation.generation):
                                await repository.raise_generation(db, conversation.key, user_id,
                                                                  conversation.generation)
                        await db.commit()
            except fence.AccountDeleting:
                skipped += len(found)
        after = ids[-1]
    counts = {"threads": adopted, "skipped": skipped, "unparsed": unparsed}
    log_event(logger, "conversation_threads_adopted", **counts)
    return counts
