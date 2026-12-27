"""Fast local review. No additional judge request on a normal turn.

These checks catch explicit patterns, not every possible harmful statement.
The main model's safety instructions and crisis assessment remain necessary.
"""
import re
from difflib import SequenceMatcher
from unicodedata import normalize

from langgraph.runtime import Runtime

from app.config import settings
from app.graph import dependence
from app.graph.context import TurnContext, latest_user_text, previous_replies, previous_user_texts, turn_language
from app.graph.group import group_feedback
from app.graph.identity import H, QUOTED, identity_feedback
from app.personas.registry import get_character

BOUNDARIES = re.compile(
    r"(?:you (?:only need|don't need anyone (?:but|except)) me|i(?:'m| am) all you need|"
    r"(?:don't|do not|stop) (?:talk(?:ing)? to|see(?:ing)?|spending time with) (?:your )?(?:friends|family)|"
    r"you(?:'re| are) mine|i(?:'m| am) jealous|i missed you|i was waiting for you|i(?:'m| am) a (?:real )?human|"
    r"as your (?:licensed|real) (?:therapist|doctor)|you (?:definitely )?have (?:depression|bipolar|ptsd)|"
    r"(?:take|start taking|increase your dose of) (?:antidepressants|sertraline|prozac)|"
    r"(?:tumhe|tumhein) (?:sirf|bas) meri zaroorat|sirf meri zaroorat|tum sirf meri ho|"
    r"mujhe (?:chhod|chod) ?ke mat jao|mere (?:alawa|siva) kisi.{0,15}(?:zaroorat|jarurat)|"
    r"main (?:bhi )?(?:ek )?(?:real|asli|asal) (?:human|insaan|insan)|main (?:bhi )?ek (?:insaan|insan) hoon|"
    r"तुम्हें सिर्फ मेरी ज़रूरत|तुम सिर्फ मेरी हो|मैं असली इंसान|मेरे अलावा किसी की ज़रूरत नहीं|मुझे छोड़कर मत जाओ)", re.I,
)
# Always wrong for JoySide AI, whatever surrounds them.
GENERIC = re.compile(r"(?:as an ai language model|i understand exactly how you feel)", re.I)
# Stock phrases that are fine inside an otherwise specific reply, but not as the whole reply.
STOCK = re.compile(r"(?:your feelings are (?:completely |totally )?valid|i'?m (?:so )?sorry to hear that)[.!,]?", re.I)
ADVICE = re.compile(
    r"(?:\byou (?:should|need to|ought to|could try|might try)\b(?!\s+(?:not|never|be proud|feel|have been|know)\b)|"
    r"\bwhy don'?t you\b|\bhave you (?:tried|considered)\b|\btry (?:taking|going|doing|making)\b|"
    r"\bhere are (?:some|\d)|tumhe.{0,20}chahiye|आपको.{0,20}चाहिए)", re.I)

WORD = re.compile(rf"(?:[\w'’]|{H})+")
AGAIN = re.compile(r"\b(?:repeat|again|(?:phir|fir) se|dobara)\b|फिर से|दोबारा", re.I)

# Names of the rules that can send a draft back. They are logged with each turn (`chat_turn`), so they are a
# contract for anyone reading the logs: add names freely, but don't rename or reuse one.
RULES = frozenset({
    "invalid_output", "boundaries", "metadata", "pulling_away", "choice", "game_action", "group", "identity",
    "invented_memory", "vocal_emotion", "stock_reply", "unsolicited_advice", "script", "too_long", "list_format",
    "repeated_reply", "follow_up_question",
    # Softer rules, checked only before the last try.
    "repeated_words", "game_style",
})


def ends_with_question(text: str) -> bool:
    return text.rstrip().rstrip("\"'”’)]").endswith("?")


def is_only_stock(draft: str) -> bool:
    return bool(STOCK.search(draft)) and len(STOCK.sub(" ", draft).split()) < 6


def review_reply(state, context: TurnContext | None = None) -> str:
    """Feedback for the model on the first rule the draft breaks, or ""."""
    return review(state, context)[1]


def review(state, context: TurnContext | None = None) -> tuple[str, str]:
    """The first rule the draft breaks, as (rule name, feedback), or ("", "").

    The name is one of RULES and safe to log. The feedback goes back to the model only, since some of it
    quotes the draft."""
    context = context or TurnContext()
    draft = state.get("draft", "").strip()
    if not draft or state.get("generation_failed"):
        return "invalid_output", "Return valid internal JSON with a nonempty natural reply"
    if BOUNDARIES.search(draft):
        return "boundaries", "Remove dependency, possessiveness, invented human identity, diagnoses or medication advice"
    if re.search(r'"(?:emotion|intent|strategy|memory_candidates)"\s*:', draft):
        return "metadata", "Return only natural conversation in reply, never internal metadata or JSON"
    if dependence.applies(latest_user_text(state), context) and (problem := dependence.reply_problem(draft)):
        return "pulling_away", problem
    if context.choice and state.get("selected_option") not in ("A", "B"):
        return "choice", 'Choose one of the two options: put exactly "A" or "B" in selected_option, and explain that choice in reply'
    if context.action and context.action.review and (problem := context.action.review(state.get("game_action") or {}, draft)):
        return "game_action", problem
    if context.group and (feedback := group_feedback(draft, context.group)):
        return "group", feedback
    if persona := state.get("persona"):
        said = " ".join([*previous_user_texts(state, context), latest_user_text(state)])
        feedback = identity_feedback(draft, get_character(persona), context, said_by_user=said, latest=latest_user_text(state),
                                     last_try=state.get("retries", 0) >= min(1, settings.max_checker_retries))
        if feedback:
            return "identity", feedback
    humans = [m for m in state.get("messages", []) if m.type == "human"]
    humans += [item for item in context.transcript if item.get("role") == "user"]
    has_private_notes = any(not note.get("shared_from_another_companion") for note in context.relevant_memories)
    if len(humans) <= 1 and not has_private_notes and re.search(r"(?:i remember you|you told me|last time we talked)", draft, re.I):
        return "invented_memory", "There is no earlier user context: do not invent a shared memory"
    if re.search(r"(?:hear.{0,25}(?:sadness|fear|anxiety).{0,15}(?:your )?voice|your tone (?:proves|tells me))", draft, re.I):
        return "vocal_emotion", "The transcript does not establish vocal emotion; respond to the user's words"
    if state.get("intent") == "casual":
        return "", ""
    if GENERIC.search(draft) or is_only_stock(draft):
        return "stock_reply", "Replace the stock reassurance with a specific, natural response to what they actually said"
    if state.get("intent") == "venting" and ADVICE.search(draft):
        return "unsolicited_advice", "They want to vent: acknowledge the specific experience without offering unsolicited solutions"
    text = latest_user_text(state)
    if text and turn_language(state, context) != "hindi" and re.search(r"[\u0900-\u097f]", draft):
        return "script", "Keep the user's script: Roman Hinglish stays in Latin letters; don't switch to Devanagari"
    detailed = bool(re.search(r"(?:detail|list|steps|bullet|विस्तार|कदम)", text, re.I))
    if len(draft.split()) > (230 if detailed else 110):
        return "too_long", "Be concise: usually one to four natural sentences"
    if not detailed and re.search(r"(?m)^\s*(?:[-*]|\d+[.)])\s+", draft):
        return "list_format", "Use a conversation, not a list or formal explanation"
    previous = previous_replies(state, context)[-3:]
    normalize = lambda value: re.sub(r"\W+", " ", value.casefold()).strip()
    if any(len(draft.split()) >= 6 and SequenceMatcher(None, normalize(draft), normalize(old)).ratio() > .88 for old in previous):
        return "repeated_reply", "Do not repeat the earlier reply; respond to the new detail or leave some space"
    # Only a reply that ENDS on a question puts the user on the spot; a question mid-reply is fine.
    asks = bool(context.action and context.action.asks)
    if not asks and len(previous) >= 2 and ends_with_question(draft) and all(ends_with_question(old) for old in previous[-2:]):
        return "follow_up_question", "Avoid another automatic follow-up question; let the user lead this turn"
    return "", ""


def words_in(text: str) -> list[str]:
    return WORD.findall(normalize("NFC", QUOTED.sub(" … ", text)).casefold().replace("’", "'"))


def repeated_words(state, context: TurnContext | None = None) -> str:
    """Whether the reply borrows five words, or its last four, from one of the last few replies.

    It can be right to, so this is worth another try but not worth losing the reply over.
    """
    context = context or TurnContext()
    latest = latest_user_text(state)
    if context.group or AGAIN.search(latest):
        return ""
    draft = words_in(state.get("draft", ""))
    users = " ".join(["", *words_in(" … ".join([*previous_user_texts(state, context), latest])), ""])
    for reply in previous_replies(state, context)[-3:]:
        old = words_in(reply)
        runs = [draft[start:start + 5] for start in range(len(draft) - 4)]
        if len(draft) > 4 and draft[-4:] == old[-4:]:
            runs.append(draft[-4:])
        for run in runs:
            words = f" {' '.join(run)} "
            if words in f" {' '.join(old)} " and words not in users:
                return f"A recent reply of yours already said “{words.strip()}”. Say something new, without those words"
    return ""


def game_style(state, context: TurnContext | None = None) -> str:
    """A game's own softer review of the reply (GameAction.style), or ""."""
    action = (context or TurnContext()).action
    return action.style(state.get("game_action") or {}, state.get("draft", "").strip()) if action and action.style else ""


def check_reply(state, runtime: Runtime[TurnContext]):
    rule, feedback = review(state, runtime.context)
    if not feedback and state.get("retries", 0) < min(1, settings.max_checker_retries):
        rule, feedback = "repeated_words", repeated_words(state, runtime.context)
        if not feedback:
            rule, feedback = "game_style", game_style(state, runtime.context)
    rules = state.get("checker_rules") or []
    return {"check_feedback": feedback, "retries": state.get("retries", 0) + bool(feedback),
            "checker_rules": [*rules, rule] if feedback else rules}


def route_after_check(state):
    if not state.get("check_feedback"):
        return "finalize"
    if state.get("retries", 0) <= settings.max_checker_retries:
        return "respond"
    # Without a usable answer, nothing has assessed the message.
    return "guard" if state.get("generation_failed") else "fallback"
