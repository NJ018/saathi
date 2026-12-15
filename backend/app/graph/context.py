"""Small, deterministic context helpers; no emotion inference from audio."""
import re
from collections.abc import Callable
from dataclasses import dataclass

from app.config import settings


@dataclass(frozen=True)
class GroupContext:
    """A conversation with several companions, as the one replying sees it.

    Built by app.services.group_talk from the server's record of who is taking part. `said_since`
    holds what other companions have already answered to the user's latest message.
    """

    activity: str
    people: tuple[dict, ...]            # everyone taking part: {"name", "who", "here_as"}
    name: str                           # the companion replying
    others: tuple[tuple[str, ...], ...] = ()    # how each other companion's name may be written
    away: tuple[str, ...] = ()          # companions the message mentions who aren't taking part
    earlier: str = ""                   # older lines, shortened
    meant_for: str = "everyone"         # "you", "everyone" or another companion's name
    said_since: tuple[dict, ...] = ()
    heard: tuple[str, ...] = ()         # companions who have said something in front of this one
    pronouns: tuple[tuple[str, str], ...] = ()  # (name, pronouns) of each other companion
    # What this companion is to do now, when the caller decides it (a Truth or Dare step). Written by the
    # server from its own records; anything a user wrote is quoted inside it as data. Replaces the closing
    # "you answer it" instruction.
    cue: str = ""


@dataclass(frozen=True)
class GameAction:
    """A game move proposed in the same reply, as a 20 Questions guesser or host makes one.

    The server writes `instruction` and decides what is acceptable through `review`, which sees the move's
    own keys and the reply; anything it refuses is written again, like any other reply the review rejects.
    The model only proposes: the game checks the move again before recording anything."""

    instruction: str = ""
    fields: tuple[str, ...] = ()        # extra JSON keys the reply carries, returned as the state's `game_action`
    keys: str = ""                      # how those keys read in the JSON contract
    review: Callable[[dict, str], str] | None = None    # (the move's keys, the reply) -> what's wrong, or ""
    asks: bool = False                  # the move is a question each time, so ending on one isn't a habit
    # A softer review, checked on the first try only, like repeated words: it never refuses a reply by itself,
    # though the retry it asks for uses the turn's one retry.
    style: Callable[[dict, str], str] | None = None


@dataclass(frozen=True)
class TurnContext:
    """Account data and consented notes for one invocation, outside graph checkpoints."""

    preferred_name: str = ""
    age_group: str | None = None
    preferred_language: str | None = None
    gender: str | None = None           # only if the user gave it
    hindi_address: str = "neutral"
    memory_consent: bool = False
    relevant_memories: tuple[dict, ...] = ()
    # Temporary (uncheckpointed) chats only: recent turns supplied by the user's
    # device as {"role": "user" | "assistant", "text": ...}. Untrusted context.
    transcript: tuple[dict, ...] = ()
    # Play Together chat only: a read-only match summary built by the server from
    # stored game data (app.services.games.game_context). Never user text.
    game: str = ""
    # Shared conversations only. `transcript` then also holds other companions' lines, under the
    # role "companion", so that they're never taken for this one's own replies.
    group: GroupContext | None = None
    # A Would You Rather choice: the two options as shown, A then B. The reply must then pick one in
    # `selected_option` and explain it, in the same request. Server data; a user's own options are quoted.
    choice: tuple[str, ...] = ()
    # A game move made in the same reply (20 Questions). Server data; anything a user wrote is quoted in it.
    action: GameAction | None = None


def latest_user_text(state):
    return next((m.content for m in reversed(state.get("messages", [])) if m.type == "human"), "")


# Roman-script Hindi words that rarely occur in English sentences. Words that are
# also common English ("main", "sun", "to", "par", "lag") are deliberately excluded.
HINGLISH_WORDS = re.compile(
    r"\b(?:yaar|yar|aaj|mujhe|mujhko|mera|meri|mere|nahi|nahin|nhi|bahut|bohot|bhot|kaise|kaisa|kaisi|"
    r"kya|kyun|kyu|bas|hai|hain|hoon|hun|karu|karun|karna|raha|rahi|rahe|tha|thi|achha|accha|acha|"
    r"theek|thik|kuch|kabhi|abhi|zyada|jyada|thoda|pata|lagta|lagti|gaya|gayi|dost|ghar|dimaag|khushi|"
    r"dukh|pareshan|samajh|batao|chahiye|chahta|chahti|sakta|sakti|tumhe|tumhein|aap|maine|apna|apni|"
    r"wala|wali|kahan|kaun|phir|matlab|bilkul|haan|khana)\b", re.I)


def language_hint(text):
    if re.search(r"[\u0900-\u097f]", text):
        return "hindi"
    if HINGLISH_WORDS.search(text):
        return "hinglish"
    return "english"


def carries_little_language(text: str) -> bool:
    """True for replies such as "ok", "hmm", "😂" or a name, which don't establish a language."""
    return len(re.findall(r"[A-Za-z\u0900-\u097f']+", text)) <= 2


def reply_language(text: str, preferred_language: str | None = None, previous: tuple[str, ...] | list[str] = ()) -> str:
    """Pick the reply language: explicit request, then the message's own signal,
    then (for brief messages) the conversation's recent language, then the profile."""
    explicit = re.search(r"\bin\s+(english|hindi|hinglish)\b|\b(english|hindi|hinglish)\s+(?:mein|me)\b|\bdevanagari\b", text, re.I)
    if explicit:
        return (explicit.group(1) or explicit.group(2) or "hindi").lower()
    indicated = language_hint(text)
    if indicated != "english":
        return indicated
    if carries_little_language(text):
        for earlier in reversed(previous):
            if (hint := language_hint(earlier)) != "english":
                return hint
            if not carries_little_language(earlier):
                break
    return preferred_language or indicated


def previous_user_texts(state, context: "TurnContext | None" = None) -> list[str]:
    """Earlier user messages in this conversation, oldest first, excluding the latest."""
    humans = [m.content for m in state.get("messages", []) if m.type == "human" and isinstance(m.content, str)]
    earlier = [item["text"] for item in (context.transcript if context else ()) if item.get("role") == "user"]
    return [*earlier, *humans[:-1]]


def previous_replies(state, context: "TurnContext | None" = None) -> list[str]:
    """Earlier companion replies, oldest first, from the checkpoint or a temporary chat's transcript."""
    replies = [m.content for m in state.get("messages", []) if m.type == "ai" and isinstance(m.content, str)]
    if not replies and context:
        replies = [item["text"] for item in context.transcript if item.get("role") == "assistant"]
    return replies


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
