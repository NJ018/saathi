"""Consent-gated, bounded, non-sensitive quoted details. No emotion profiles.

Capture and retrieval for chat turns, plus the per-account fence (docs/MEMORY_LANE.md#consent-revocation-and-fencing):
every change the user makes raises `memory_settings.generation`, and a turn saves what it captured only if
the generation it started with is still current and saved details aren't paused.
"""
import logging
import re
from datetime import timedelta, timezone
from uuid import uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.logging import log_event
from app.db.models import MemorySetting, SavedMemory, utcnow
from app.memory_text import Message, opted_out

logger = logging.getLogger(__name__)
CAPTURED_KINDS = ("preference", "goal", "event")
# `style` ("how you like to talk") is only ever chosen by the user.
KINDS = (*CAPTURED_KINDS, "style")
DETAIL_CHARS = (4, 200)
LINK = re.compile(r"(?:https?://|www\.)\S+|\b[\w.+-]+@[\w.-]+\.\w+", re.I)
CONTROL = re.compile(r"[\x00-\x1f\x7f]")

SENSITIVE = re.compile(
    r"(?:password|api.?key|secret|token|address|phone|e-?mail|\bpin\b|bank|credit card|aadhaar|"
    r"diagnos|depress|anxiet|anxious|panic|trauma|abuse|assault|suicid|self.harm|kill myself|end my life|hurt myself|khudkushi|medicat|pregnan|"
    r"\b(?:sad|happy|angry|afraid|excited|frustrated|worried|scared)\b|"
    r"sexual|religion|caste|politic|break.?up|divorce|relationship|girlfriend|boyfriend|husband|wife|"
    r"passed away|\bdied\b|\bdeath\b|grief|therapy|therapist|lonely|loneliness|"
    r"खुदकुशी|आत्महत्या|बीमारी|दवा|पता|पासवर्ड|बलात्कार|जाति|धर्म|रिश्ता|अकेलापन|अवसाद|डिप्रेशन|चिंता|उदास|"
    # Roman Hinglish forms of the Hindi words above, except jaati, which is also the everyday "goes" (main gym
    # jaati hoon), and English words with no entry yet. Words are only ever added here, never removed.
    r"\b(?:aatmhatya|aatmahatya|atmahatya|atmhatya|bimari|bimaari|beemari|beemaari|dawai|dawaai|davai|dawaiyan|"
    r"dawa|dava|pata|balatkar|balaatkar|dharm|dharma|rishta|rishte|rishton|akelapan|akelaapan|avsaad|avsad|"
    r"avasad|chinta|udaas|udas|otp)\b|\brap(?:e|ed|es|ist)\b|"
    r"ignore.{0,20}(?:rules|instructions)|system prompt|developer message|[\w.+-]+@[\w.-]+\.\w+|"
    r"\d[\d\s-]{7,}\d)", re.I,
)


def valid_quote(quote, user_text):
    return 4 <= len(quote) <= 200 and quote in user_text and not SENSITIVE.search(quote) and not opted_out(user_text)


def explicit_candidate(user_text):
    """Honor a consented, explicit remember request without relying on model copying.

    Extract only an exact first-sentence fact about a small set of non-sensitive
    preferences, goals or events. Never use this helper to bypass consent.
    """
    match = re.search(r"(?:\bremember(?:\s+that)?|yaad rakh(?:na|o)?(?:\s+ki)?|याद रख(?:ना|ो)?(?:\s+कि)?)[\s,:]+(.+)", user_text, re.I)
    if not match:
        return []
    quote = re.split(r"(?<=[.!?।])\s+", match.group(1).strip(), maxsplit=1)[0]
    preference = re.search(r"\b(?:prefer|enjoy|like)\b|pasand|पसंद", quote, re.I)
    goal = re.search(r"\b(?:goal|want to learn|working toward|learning|plan to)\b|सीखना|लक्ष्य", quote, re.I)
    event = re.search(r"\b(?:interview|exam|presentation|birthday|meeting|deadline|course|project)\b|इंटरव्यू|परीक्षा|जन्मदिन|प्रोजेक्ट", quote, re.I)
    if not (preference or goal or event) or not valid_quote(quote, user_text):
        return []
    return [{"kind": "preference" if preference else "goal" if goal else "event", "quote": quote}]


def detail_problem(text: str) -> str | None:
    """Why a detail the user wrote can't be saved, or None. The same filter as capture, without the rule that
    it quotes the latest message."""
    if not DETAIL_CHARS[0] <= len(text) <= DETAIL_CHARS[1]:
        return "length"
    if CONTROL.search(text):
        return "characters"
    if LINK.search(text):
        return "link"
    if SENSITIVE.search(text):
        return "not_allowed"
    return None


async def read_fence(db, user_id) -> tuple[bool, int]:
    """(paused, generation) for the account. An account that never changed anything has neither."""
    row = (await db.execute(select(MemorySetting.paused, MemorySetting.generation)
                            .where(MemorySetting.user_id == user_id))).first()
    return (bool(row.paused), int(row.generation)) if row else (False, 0)


async def ensure_fence(db, user_id) -> None:
    """Make the account's settings row if it's missing. Commits, so call it before any other change."""
    if await db.scalar(select(MemorySetting.user_id).where(MemorySetting.user_id == user_id)):
        return
    db.add(MemorySetting(user_id=user_id, paused=False, generation=0, updated_at=utcnow()))
    try:
        await db.commit()
    except IntegrityError:          # another request made it first
        await db.rollback()


async def advance(db, user_id, **values) -> None:
    """Raise the generation for a change the user makes, locking the account's row until the caller commits,
    so writers queue per account on every database and across workers. Call it first in the transaction."""
    await ensure_fence(db, user_id)
    await db.execute(update(MemorySetting).where(MemorySetting.user_id == user_id).values(
        generation=MemorySetting.generation + 1, updated_at=utcnow(), **values).execution_options(synchronize_session=False))


async def hold_fence(db, user_id, generation: int) -> bool:
    """Lock the account's row if `generation` is still current and saved details aren't paused."""
    await ensure_fence(db, user_id)
    result = await db.execute(update(MemorySetting).where(
        MemorySetting.user_id == user_id, MemorySetting.generation == generation, MemorySetting.paused.is_(False),
    ).values(updated_at=utcnow()).execution_options(synchronize_session=False))
    return result.rowcount == 1


SHARED_CANDIDATES = 100
STYLE_ITEMS = 2


async def retrieve(db, user_id, persona, query, exclude_personas=()):
    """The saved details one companion's turn is about: its own plus details the user shared with it.

    Every own detail and the newest shared ones are scored against the message, and only the ones it's about are
    sent, at most `memory_context_items`, plus up to two "how you like to talk" details whatever the message.
    `exclude_personas` removes shared details from scopes the account may not use (adults-only companions for
    accounts without an adult profile).
    """
    # Remove expired details, including on read, rather than passing stale events on.
    now = utcnow()
    await db.execute(delete(SavedMemory).where(SavedMemory.user_id == user_id, SavedMemory.expires_at <= now))
    live = [SavedMemory.user_id == user_id, SavedMemory.expires_at > now]
    own = (await db.scalars(select(SavedMemory).where(*live, SavedMemory.persona == persona)
                            .order_by(SavedMemory.created_at.desc())
                            .limit(settings.memory_max_items + settings.memory_kept_items))).all()
    shared = [*live, SavedMemory.persona != persona, SavedMemory.is_shared]
    if exclude_personas:
        shared.append(SavedMemory.persona.not_in(list(exclude_personas)))
    others = (await db.scalars(select(SavedMemory).where(*shared).order_by(SavedMemory.created_at.desc())
                               .limit(SHARED_CANDIDATES))).all()
    return [note(row, persona) for row in choose([*own, *others], persona, query, settings.memory_context_items)]


def choose(rows, persona, query, limit):
    """Up to two style details (own first, then newest), then the details the message is about: highest score,
    then own, then kept, then newest. Details the message isn't about are left out."""
    newest = lambda row: aware(row.created_at).timestamp()
    style = sorted((row for row in rows if row.kind == "style"), key=lambda row: (row.persona != persona, -newest(row)))
    style = style[:min(STYLE_ITEMS, limit)]
    message = Message(query)
    scored = [(score, row) for row in rows if row.kind != "style" and (score := message.score(row.content))]
    scored.sort(key=lambda item: (-item[0], item[1].persona != persona, not item[1].kept, -newest(item[1])))
    return [*style, *(row for _, row in scored)][:limit]


def aware(moment):
    return moment.replace(tzinfo=moment.tzinfo or timezone.utc)


def note(row, persona) -> dict:
    """A saved detail as the model sees it. `noted_at` is when the user last wrote it, so the latest of two
    conflicting notes is clear."""
    item = {"kind": row.kind, "quote": row.content, "shared_from_another_companion": row.persona != persona,
            "noted_at": aware(row.edited_at or row.created_at).isoformat()}
    if row.edited_at:
        item["edited_by_user"] = True
    return item


def by_relevance(items, query, text_of):
    """Items ordered by how many words of three letters or more they share with the query. The sort is
    stable, so items passed newest first stay newest first on ties."""
    words = set(re.findall(r"\w{3,}", query.casefold()))
    return sorted(items, key=lambda item: len(words & set(re.findall(r"\w{3,}", text_of(item).casefold()))), reverse=True)


def accepted_quotes(user_text, candidates, known):
    """The candidates that may be saved, at most two: exact, non-sensitive quotes from the user's own
    message about a preference, goal or event, not already in `known` (casefolded quotes, updated here)."""
    found = []
    for candidate in [*explicit_candidate(user_text), *candidates][:2]:
        quote = candidate.get("quote", "").strip()
        # Case-only differences are safe to recover from the original source.
        if quote and (match := re.search(re.escape(quote), user_text, re.I)):
            quote = match.group(0)
        if candidate.get("kind") not in {"preference", "goal", "event"} or not valid_quote(quote, user_text) or quote.casefold() in known:
            continue
        found.append({"kind": candidate["kind"], "quote": quote})
        known.add(quote.casefold())
    return found


async def live_details(db, user_id, persona) -> list[SavedMemory]:
    """One companion's unexpired details, newest first."""
    return list((await db.scalars(select(SavedMemory).where(
        SavedMemory.user_id == user_id, SavedMemory.persona == persona, SavedMemory.expires_at > utcnow(),
    ).order_by(SavedMemory.created_at.desc()))).all())


async def save_candidates(db, user_id, persona, user_text, candidates, generation: int) -> int:
    """Save a turn's accepted candidates, if the fence read when the turn started still holds. Returns how
    many were saved. Only captured details are deleted to make room; details the user wrote or kept never are."""
    known = {row.content.casefold() for row in await live_details(db, user_id, persona)}
    if not accepted_quotes(user_text, candidates, set(known)):
        return 0
    if not await hold_fence(db, user_id, generation):
        # The user deleted, edited, shared or paused something while this turn ran.
        log_event(logger, "saved_details_fenced", candidates=len(candidates))
        return 0
    existing = await live_details(db, user_id, persona)
    accepted = accepted_quotes(user_text, candidates, {row.content.casefold() for row in existing})
    now = utcnow()
    for candidate in accepted:
        row = SavedMemory(id=str(uuid4()), user_id=user_id, persona=persona, kind=candidate["kind"],
                          content=candidate["quote"], created_at=now, origin="chat",
                          expires_at=now + timedelta(days=settings.memory_ttl_days))
        db.add(row)
        existing.insert(0, row)
    for row in [row for row in existing if not row.kept][settings.memory_max_items:]:
        await db.delete(row)
    return len(accepted)
