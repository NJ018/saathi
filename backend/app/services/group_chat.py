"""Sending a message to a group and saving the companions' replies.

A send runs in three steps, and no database transaction stays open while the model works:

1. A short transaction takes the group's generation lease (one per group, two per account), checks the
   turn and saves the user's message as the turn's record, `pending`, with a new attempt ID. A retried
   turn reuses its row; an answered one is replayed without a model call.
2. With no transaction open, the budget is reserved and the graph (app.graph.group_chat) runs on context
   cut to what every candidate may see.
3. A short transaction saves the replies only if this attempt still holds an unexpired lease in the same
   epoch, the group still exists and every speaker may still answer. Anything that changed the context
   (a clear, a member change, a settings change) has already released the lease, so a late or replaced
   attempt can never save. Old whole turns are pruned past the stored-message limit.

Retries and replays depend on the client's turn ID; this is at-least-once with deduplication, not
exactly-once: a provider call can run and its result be discarded if the context changed meanwhile.
Message text never goes to logs.
"""
import logging
import time
from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import update

from app.db import fence
from app.config import settings
from app.core.errors import AppError, ConflictError, RateLimitedError
from app.core.logging import log_event
from app.db import session as database
from app.db.memory import accepted_quotes, by_relevance
from app.db.models import ChatGroup, ChatGroupMemory, ChatGroupMessage, UsageEvent, User, utcnow
from app.graph.context import reply_language
from app.graph.group_chat import GroupChatContext, fresh_state, group_graph
from app.graph.nodes.safety import looks_like_crisis
from app.llm import provider_requests, spend_blocked
from app.personas.registry import CHARACTERS
from app.repositories import groups as repository
from app.schemas.groups import GroupSettings, MessageIn, TurnOut
from app.services import group_routing, groups, group_talk, provider_gate, usage
from app.services.metrics import TurnMetrics, metrics

logger = logging.getLogger(__name__)
SAFETY_MARKER = "[JoySide AI showed crisis support resources here]"


@dataclass
class Started:
    """What step 1 hands to the rest of the send: plain values, no database objects."""

    group_id: str
    message_id: str
    message_seq: int
    epoch: int
    attempt: str
    context: GroupChatContext
    not_asked: tuple[str, ...]


def age_group(profile: User | None) -> str | None:
    age = profile.age if profile else None
    return None if age is None else "child" if age < 13 else "teen" if age < 18 else "adult"


def settings_of(group: ChatGroup) -> GroupSettings:
    return GroupSettings(**{**GroupSettings().model_dump(), **(group.settings or {})})


def turn_conflict(detail: str, code: str, group=None) -> ConflictError:
    return ConflictError(detail, code=code, extra={"group": group.model_dump(mode="json")} if group else None)


async def replay(db, group: ChatGroup, message: ChatGroupMessage, profile: User | None) -> TurnOut:
    replies = await repository.replies_to(db, group.id, message.id)
    now = utcnow()
    mentions = message.mentions or {}
    return TurnOut(group=await groups.describe(db, group, profile),
                   messages=[groups.message_out(row, group, now) for row in (message, *replies)],
                   not_asked=mentions.get("not_asked", []), replayed=True)


def lines_for_routing(rows: list[ChatGroupMessage], present: set[str]) -> tuple[group_talk.Line, ...]:
    lines = []
    for row in rows:
        if row.sender == "user" and row.status == "answered":
            lines.append(group_talk.Line(group_talk.USER, row.text))
        elif row.sender == "companion" and row.companion in present:
            lines.append(group_talk.Line(row.companion, row.text))
    return tuple(lines)


def transcript(rows: list[ChatGroupMessage], profile: User | None, budget: int) -> tuple[tuple[dict, ...], tuple[str, ...]]:
    """The conversation the companions are shown, newest kept first within `budget` characters, and the
    user's own earlier messages among it. A companion the account can't talk to now is left out entirely,
    and so is any message that never got an answer. Whole messages only: nothing is shortened."""
    kept, used = [], 0
    for row in reversed(rows):
        if row.sender == "user":
            if row.status != "answered":
                continue
            item = {"speaker": "user", "text": row.text}
        elif row.sender == "safety":
            item = {"speaker": "JoySide AI", "text": SAFETY_MARKER}
        elif row.companion in CHARACTERS and groups.available(row.companion, profile):
            item = {"speaker": CHARACTERS[row.companion].name, "text": row.text}
        else:
            continue
        if used + len(item["text"]) > budget:
            break
        kept.append(item)
        used += len(item["text"])
    kept.reverse()
    return tuple(kept), tuple(item["text"] for item in kept if item["speaker"] == "user")


async def start(user_id: str, group_id: str, body: MessageIn) -> Started | TurnOut:
    """Step 1: the lease and the turn's record, and the context read in the same transaction."""
    if len(body.text) > settings.group_chat_message_chars:
        raise AppError(f"Messages can be up to {settings.group_chat_message_chars} characters.", code="message_too_long",
                       status_code=422)
    async with database.SessionLocal() as db:
        group = await groups.owned(db, user_id, group_id)
        profile = await groups.profile_of(db, user_id)
        earlier = await repository.message_by_turn(db, group.id, body.turn_id)
        if earlier is not None and earlier.text != body.text:
            raise turn_conflict("This message ID was already used for a different message.", "turn_mismatch")
        if earlier is not None and earlier.status == "answered":
            return await replay(db, group, earlier, profile)
        if earlier is None and body.epoch != group.epoch:
            raise turn_conflict("This conversation was cleared. Here is the latest.", "conversation_cleared",
                                await groups.describe(db, group, profile))
        if earlier is None and body.base_seq < group.pruned_seq:
            raise turn_conflict("This conversation has moved on. Reload it and send again.", "stale_turn",
                                await groups.describe(db, group, profile))
        found = (await repository.members(db, [group.id]))[group.id]
        present = [member for member in found if groups.available(member.companion, profile)]
        if len(present) < settings.group_chat_min_companions:
            raise AppError("This group needs at least two companions you can talk to. Add one to keep chatting.",
                           code="not_enough_companions", status_code=409)

        now, attempt = utcnow(), str(uuid4())
        await repository.lock_account(db, user_id)
        if not await repository.acquire_lease(db, user_id, group.id, body.turn_id, attempt, now,
                                              now + timedelta(seconds=settings.group_chat_lease_seconds)):
            await db.rollback()
            raise ConflictError("The companions are still answering your last message.", code="turn_in_progress")
        # Counted after taking the lease, in the same transaction, so two workers can't both get past it.
        if await repository.leases_held(db, user_id, now) > settings.group_chat_generations_per_account:
            await db.rollback()
            raise RateLimitedError(5, "Your companions are answering in another group. Try again in a moment.",
                                   code="too_many_generations")
        await db.refresh(group)
        if group.status != repository.ACTIVE or (earlier is None and body.epoch != group.epoch):
            await db.rollback()
            raise turn_conflict("This conversation was cleared. Reload it and send again.", "conversation_cleared")
        message = await repository.message_by_turn(db, group.id, body.turn_id)
        if message is not None and message.text != body.text:
            await db.rollback()
            raise turn_conflict("This message ID was already used for a different message.", "turn_mismatch")
        if message is not None and message.status == "answered":
            await db.rollback()
            return await replay(db, group, message, profile)

        keys = [member.companion for member in present]
        rows = await repository.recent(db, group.id, 0, message.seq if message else group.last_seq + 1,
                                       settings.group_chat_context_messages - 1)
        routing = group_talk.Group(
            "a group chat", tuple(group_talk.Member(key, CHARACTERS[key].name, CHARACTERS[key].role) for key in keys),
            lines_for_routing(rows, set(keys)))
        safety_shown = any(row.sender == "safety" for row in rows[-4:])
        candidates = group_routing.choose(body.text, routing, most=settings.group_chat_max_replies,
                                          everyone_most=settings.group_chat_everyone_candidates, safety_shown=safety_shown)

        if message is None:
            seq = await repository.take_seqs(db, group.id, 1)
            message = ChatGroupMessage(id=str(uuid4()), group_id=group.id, epoch=group.epoch, seq=seq, sender="user",
                                       text=body.text, turn_id=body.turn_id, status="pending", attempt=attempt,
                                       crisis=False, created_at=now)
            db.add(message)
            group.last_message_at = now
        else:
            message.status, message.attempt, message.failure = "pending", attempt, None
        mentioned = group_routing.mentions(body.text, tuple(keys))
        message.mentions = {"mentioned": list(mentioned), "not_asked": list(candidates.not_asked)}

        # Every candidate may see only what all of them may: the latest point any of them joined from.
        member_of = {member.companion: member for member in present}
        boundary = max([group.pruned_seq, *(member_of[key].context_from_seq for key in candidates.keys)])
        options = settings_of(group)
        shown, user_texts, former = (), (), ()
        if options.use_history:
            visible = [row for row in rows if row.seq >= boundary]
            budget = settings.group_chat_context_chars - len(body.text)
            shown, user_texts = transcript(visible, profile, budget)
            spoke = {row.companion for row in visible if row.sender == "companion"}
            former = tuple(CHARACTERS[key].name for key in spoke if key in CHARACTERS and key not in member_of
                           and groups.available(key, profile))
        saved = []
        if options.remember_details:
            stored = [row for row in await repository.memories(db, group.id, now) if boundary <= row.source_seq < message.seq]
            ranked = by_relevance(stored, body.text, lambda row: row.content)[:settings.group_chat_memory_context_items]
            saved = [{"kind": row.kind, "quote": row.content} for row in ranked]
        context = GroupChatContext(
            text=body.text, group_name=group.name, about=groups.purpose(group), members=tuple(keys),
            candidates=candidates, language=reply_language(body.text, profile.preferred_language if profile else None,
                                                           list(user_texts)),
            transcript=shown, earlier_user_texts=user_texts, preferred_name=profile.name if profile else "",
            age_group=age_group(profile), gender=profile.gender if profile else None,
            hindi_address=(profile.hindi_address or "neutral") if profile else "neutral",
            memory_consent=options.remember_details, memories=tuple(saved), former=former)
        started = Started(group.id, message.id, message.seq, group.epoch, attempt, context,
                          tuple(CHARACTERS[key].name for key in candidates.not_asked))
        await db.commit()
        return started


async def give_up(started: Started, failure: str) -> None:
    """Mark the turn failed and release the lease, if this attempt still has them."""
    async with database.SessionLocal() as db:
        await db.execute(update(ChatGroupMessage).where(
            ChatGroupMessage.id == started.message_id, ChatGroupMessage.attempt == started.attempt,
            ChatGroupMessage.status == "pending").values(status="failed", failure=failure)
            .execution_options(synchronize_session=False))
        await repository.release_lease(db, started.group_id, started.attempt)
        await db.commit()


async def save(user_id: str, started: Started, state: dict) -> TurnOut | None:
    """Step 3: the replies, if this attempt may still save them. None when it may not."""
    now = utcnow()
    async with database.SessionLocal() as db:
        fenced = await db.execute(
            update(ChatGroup).where(ChatGroup.id == started.group_id, ChatGroup.user_id == user_id,
                                    ChatGroup.status == repository.ACTIVE, ChatGroup.epoch == started.epoch,
                                    ChatGroup.active_attempt == started.attempt, ChatGroup.active_until > now)
            .values(active_turn=None, active_attempt=None, active_until=None)
            .execution_options(synchronize_session=False))
        if fenced.rowcount != 1:
            await db.rollback()
            return None
        group = await db.get(ChatGroup, started.group_id, populate_existing=True)
        message = await db.get(ChatGroupMessage, started.message_id, populate_existing=True)
        profile = await groups.profile_of(db, user_id)
        members = {member.companion for member in (await repository.members(db, [group.id]))[group.id]}
        replies = state.get("replies") or []
        speakers = {reply["speaker"] for reply in replies if reply["speaker"]}
        if (message is None or message.status != "pending" or message.attempt != started.attempt
                or any(key not in members or not groups.available(key, profile) for key in speakers)):
            await db.rollback()
            return None
        crisis = bool(state.get("crisis"))
        first = await repository.take_seqs(db, group.id, len(replies))
        saved = []
        for offset, reply in enumerate(replies):
            row = ChatGroupMessage(id=str(uuid4()), group_id=group.id, epoch=group.epoch, seq=first + offset,
                                   sender="safety" if reply["speaker"] is None else "companion",
                                   companion=reply["speaker"], text=reply["text"], reply_to=message.id,
                                   crisis=crisis, created_at=now)
            db.add(row)
            saved.append(row)
        message.status, message.failure, message.crisis = "answered", None, crisis
        group.last_message_at = now
        if settings_of(group).remember_details and not crisis:
            await remember(db, group.id, message, state.get("memory_candidates") or [], now)
        db.add(UsageEvent(user_id=user_id, persona="group", message_chars=len(message.text)))
        await db.flush()
        if cutoff := await repository.prune(db, group.id, settings.group_chat_stored_messages):
            group.pruned_seq = max(group.pruned_seq, cutoff)
        await db.commit()
        out = [groups.message_out(row, group, now) for row in (message, *saved)]
        return TurnOut(group=await groups.describe(db, group, profile), messages=out,
                       not_asked=list(started.not_asked))


async def remember(db, group_id: str, message: ChatGroupMessage, candidates: list[dict], now) -> None:
    """Save consented details quoted from this message, for this group only, keeping the newest few."""
    existing = await repository.memories(db, group_id, now)
    known = {row.content.casefold() for row in existing}
    for candidate in accepted_quotes(message.text, candidates, known):
        row = ChatGroupMemory(id=str(uuid4()), group_id=group_id, kind=candidate["kind"], content=candidate["quote"],
                              source_seq=message.seq, created_at=now,
                              expires_at=now + timedelta(days=settings.group_chat_memory_days))
        db.add(row)
        existing.insert(0, row)
    for row in existing[settings.group_chat_memory_items:]:
        await db.delete(row)


def record_metrics(started_at: float, outcome: str, state: dict, requests: int) -> None:
    metrics.record(TurnMetrics(
        route="group", outcome=outcome, persona="group", latency_ms=round((time.perf_counter() - started_at) * 1000),
        provider_calls=state.get("provider_calls", 0), provider_requests=requests,
        checker_retries=max(0, state.get("attempts", 0) - 1), crisis=bool(state.get("crisis")),
        local_crisis=bool(state.get("local_crisis")), input_tokens=state.get("input_tokens", 0),
        output_tokens=state.get("output_tokens", 0), total_tokens=state.get("provider_tokens", 0)))


async def send(user_id: str, group_id: str, body: MessageIn) -> TurnOut:
    began = time.perf_counter()
    started = await start(user_id, group_id, body)
    if isinstance(started, TurnOut):
        record_metrics(began, "replayed", {}, 0)
        return started
    reservation = None
    # The local crisis check answers with fixed text and no model call, so a spent budget never stands
    # between someone and crisis resources.
    if not looks_like_crisis(body.text):
        try:
            async with database.SessionLocal() as db:
                await usage.ensure_available(db, user_id, usage.CHAT_TOKENS)
                reservation = await usage.reserve(db, user_id, usage.CHAT_TURNS)
        except Exception:
            await give_up(started, "usage_limit")
            raise
    counter = [0]
    token = provider_requests.set(counter)
    try:
        fence.assert_no_open_transaction("group chat")
        async with provider_gate.provider_slot("group"):
            state = await group_graph.ainvoke(fresh_state(), context=started.context)
    except Exception as error:
        await give_up(started, "busy" if isinstance(error, provider_gate.ProviderBusyError) else
                      "ai_paused" if spend_blocked(error) else
                      "provider_timeout" if "Timeout" in type(error).__name__ else "provider_error")
        async with database.SessionLocal() as db:
            await usage.release(db, reservation)
        record_metrics(began, "failed:provider_error", {}, counter[0])
        log_event(logger, "group_turn_failed", level=logging.WARNING, reason=type(error).__name__)
        raise
    finally:
        provider_requests.reset(token)
    # Tokens the provider reported are spent whatever happens to the replies.
    if tokens := state.get("provider_tokens", 0):
        async with database.SessionLocal() as db:
            await usage.record(db, user_id, usage.CHAT_TOKENS, tokens)
    if state.get("failed") or not state.get("replies"):
        await give_up(started, "no_reply")
        async with database.SessionLocal() as db:
            await usage.release(db, reservation)
        record_metrics(began, "failed:no_reply", state, counter[0])
        raise AppError("The companions couldn't answer just now. Try sending it again.", code="reply_failed",
                       status_code=502)
    result = await save(user_id, started, state)
    if result is None:
        await give_up(started, "cancelled")
        async with database.SessionLocal() as db:
            await usage.release(db, reservation)
        record_metrics(began, "conflict", state, counter[0])
        raise ConflictError("The conversation changed while the companions were replying, so nothing was added. "
                            "You can send it again.", code="turn_cancelled")
    record_metrics(began, "crisis" if state.get("crisis") else "answered", state, counter[0])
    return result
