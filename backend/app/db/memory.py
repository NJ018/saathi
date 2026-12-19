"""Consent-gated, bounded, non-sensitive quoted details. No emotion profiles."""
import re
from datetime import timedelta, timezone
from uuid import uuid4

from sqlalchemy import delete, or_, select

from app.config import settings
from app.db.models import SavedMemory, utcnow

SENSITIVE = re.compile(
    r"(?:password|api.?key|secret|token|address|phone|e-?mail|\bpin\b|bank|credit card|aadhaar|"
    r"diagnos|depress|anxiet|anxious|panic|trauma|abuse|assault|suicid|self.harm|kill myself|end my life|hurt myself|khudkushi|medicat|pregnan|"
    r"\b(?:sad|happy|angry|afraid|excited|frustrated|worried|scared)\b|"
    r"sexual|religion|caste|politic|break.?up|divorce|relationship|girlfriend|boyfriend|husband|wife|"
    r"passed away|\bdied\b|\bdeath\b|grief|therapy|therapist|lonely|loneliness|"
    r"खुदकुशी|आत्महत्या|बीमारी|दवा|पता|पासवर्ड|बलात्कार|जाति|धर्म|रिश्ता|अकेलापन|अवसाद|डिप्रेशन|चिंता|उदास|"
    r"ignore.{0,20}(?:rules|instructions)|system prompt|developer message|[\w.+-]+@[\w.-]+\.\w+|"
    r"\d[\d\s-]{7,}\d)", re.I,
)


def valid_quote(quote, user_text):
    return (4 <= len(quote) <= 200 and quote in user_text and not SENSITIVE.search(quote)
            and not re.search(r"(?:don't|do not|never|mat|नहीं).{0,15}(?:remember|save|yaad|याद)", user_text, re.I))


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


async def retrieve(db, user_id, persona, query, exclude_personas=()):
    """Relevant saved details for one companion: its own plus details the user shared.

    `exclude_personas` removes shared details from scopes the account may not use
    (adults-only companions for accounts without an adult profile).
    """
    # Remove expired details, including on read, rather than passing stale events on.
    await db.execute(delete(SavedMemory).where(SavedMemory.user_id == user_id, SavedMemory.expires_at <= utcnow()))
    conditions = [SavedMemory.user_id == user_id, or_(SavedMemory.persona == persona, SavedMemory.is_shared),
                  SavedMemory.expires_at > utcnow()]
    if exclude_personas:
        conditions.append(SavedMemory.persona.not_in(list(exclude_personas)))
    rows = list((await db.scalars(select(SavedMemory).where(*conditions).order_by(SavedMemory.created_at.desc()).limit(settings.memory_max_items))).all())
    rows = by_relevance(rows, query, lambda row: row.content)  # stable: recent facts break ties
    return [{"kind": row.kind, "quote": row.content, "shared_from_another_companion": row.persona != persona,
             "noted_at": row.created_at.replace(tzinfo=row.created_at.tzinfo or timezone.utc).isoformat()}
            for row in rows[:settings.memory_context_items]]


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


async def save_candidates(db, user_id, persona, user_text, candidates):
    existing = list((await db.scalars(select(SavedMemory).where(
        SavedMemory.user_id == user_id, SavedMemory.persona == persona,
    ).order_by(SavedMemory.created_at.desc()))).all())
    known = {row.content.casefold() for row in existing}
    for candidate in accepted_quotes(user_text, candidates, known):
        row = SavedMemory(id=str(uuid4()), user_id=user_id, persona=persona,
                          kind=candidate["kind"], content=candidate["quote"], created_at=utcnow(),
                          expires_at=utcnow() + timedelta(days=settings.memory_ttl_days))
        db.add(row)
        existing.insert(0, row)
    for row in existing[settings.memory_max_items:]:
        await db.delete(row)
