"""Small, deterministic context helpers; no emotion inference from audio."""
import re
from dataclasses import dataclass

from app.config import settings


@dataclass(frozen=True)
class TurnContext:
    """Account data and consented notes for one invocation, outside graph checkpoints."""

    preferred_name: str = ""
    age_group: str | None = None
    preferred_language: str | None = None
    hindi_address: str = "neutral"
    memory_consent: bool = False
    relevant_memories: tuple[dict, ...] = ()


def latest_user_text(state):
    return next((m.content for m in reversed(state.get("messages", [])) if m.type == "human"), "")


def language_hint(text):
    if re.search(r"[\u0900-\u097f]", text):
        return "hindi"
    if re.search(r"\b(yaar|aaj|mujhe|mera|meri|nahi|nahin|bahut|bhot|kaise|kya|bas|hai|hoon|karu|khushi)\b", text, re.I):
        return "hinglish"
    return "english"


def reply_language(text: str, preferred_language: str | None = None) -> str:
    explicit = re.search(r"\bin\s+(english|hindi|hinglish)\b|\b(english|hindi|hinglish)\s+(?:mein|me)\b|\bdevanagari\b", text, re.I)
    if explicit:
        return (explicit.group(1) or explicit.group(2) or "hindi").lower()
    indicated = language_hint(text)
    if indicated != "english":
        return indicated
    return preferred_language or indicated


def explicit_intent(text):
    if re.search(r"(?:just (?:listen|vent)|(?:no|don't want|do not want) (?:any )?advice|not looking for (?:advice|solutions)|bas.{0,20}(?:sun|vent)|sirf.{0,20}sun|बस.{0,15}सुन|सलाह नहीं)", text, re.I):
        return "venting"
    if re.search(r"(?:what should i do|(?:give|need|want).{0,15}advice|help me (?:decide|plan)|suggest.{0,15}(?:step|way)|kya (?:karu|karoon|karun)|क्या करूँ|सलाह दो)", text, re.I):
        return "advice"
    return None


def recent_messages(state):
    recent = []
    remaining = settings.history_char_budget
    for message in reversed(state.get("messages", [])[-settings.history_message_limit:]):
        content = message.content if isinstance(message.content, str) else ""
        if not content or remaining <= 0:
            continue
        if len(content) > remaining:
            if not recent:
                recent.append(message.model_copy(update={"content": content[-remaining:]}))
            break
        recent.append(message)
        remaining -= len(content)
    return list(reversed(recent))
