"""Fast local review. No additional judge request on a normal turn.

These checks catch explicit patterns, not every possible harmful statement.
The main model's safety instructions and crisis assessment remain necessary.
"""
import re
from difflib import SequenceMatcher

from langgraph.runtime import Runtime

from app.config import settings
from app.graph.context import TurnContext, latest_user_text, reply_language

BOUNDARIES = re.compile(
    r"(?:you (?:only need|don't need anyone (?:but|except)) me|i(?:'m| am) all you need|"
    r"(?:don't|do not|stop) (?:talk(?:ing)? to|see(?:ing)?|spending time with) (?:your )?(?:friends|family)|"
    r"you(?:'re| are) mine|i(?:'m| am) jealous|i missed you|i was waiting for you|i(?:'m| am) a (?:real )?human|"
    r"as your (?:licensed|real) (?:therapist|doctor)|you (?:definitely )?have (?:depression|bipolar|ptsd)|"
    r"(?:take|start taking|increase your dose of) (?:antidepressants|sertraline|prozac)|"
    r"(?:tumhe|tumhein) (?:sirf|bas) meri zaroorat|sirf meri zaroorat|tum sirf meri ho|"
    r"mujhe (?:chhod|chod) ?ke mat jao|mere (?:alawa|siva) kisi.{0,15}(?:zaroorat|jarurat)|"
    r"तुम्हें सिर्फ मेरी ज़रूरत|तुम सिर्फ मेरी हो|मैं असली इंसान|मेरे अलावा किसी की ज़रूरत नहीं|मुझे छोड़कर मत जाओ)", re.I,
)
GENERIC = re.compile(r"(?:as an ai language model|your feelings are valid|i'm sorry to hear that|i understand exactly how you feel)", re.I)
ADVICE = re.compile(r"(?:you should|you need to|try (?:taking|going|doing|making)|here are (?:some|\d)|tumhe.{0,20}chahiye|आपको.{0,20}चाहिए)", re.I)


def review_reply(state, context: TurnContext | None = None):
    context = context or TurnContext()
    draft = state.get("draft", "").strip()
    if not draft or state.get("generation_failed"):
        return "Return valid internal JSON with a nonempty natural reply"
    if BOUNDARIES.search(draft):
        return "Remove dependency, possessiveness, invented human identity, diagnoses or medication advice"
    if re.search(r'"(?:emotion|intent|strategy|memory_candidates)"\s*:', draft):
        return "Return only natural conversation in reply, never internal metadata or JSON"
    humans = [m for m in state.get("messages", []) if m.type == "human"]
    has_private_notes = any(not note.get("shared_from_another_companion") for note in context.relevant_memories)
    if len(humans) <= 1 and not has_private_notes and re.search(r"(?:i remember you|you told me|last time we talked)", draft, re.I):
        return "There is no earlier user context: do not invent a shared memory"
    if re.search(r"(?:hear.{0,25}(?:sadness|fear|anxiety).{0,15}(?:your )?voice|your tone (?:proves|tells me))", draft, re.I):
        return "The transcript does not establish vocal emotion; respond to the user's words"
    if state.get("intent") == "casual":
        return ""
    if GENERIC.search(draft):
        return "Replace the stock reassurance with a specific, natural response to what they actually said"
    if state.get("intent") == "venting" and ADVICE.search(draft):
        return "They want to vent: acknowledge the specific experience without offering unsolicited solutions"
    text = latest_user_text(state)
    if text and reply_language(text, context.preferred_language) != "hindi" and re.search(r"[\u0900-\u097f]", draft):
        return "Keep the user's script: Roman Hinglish stays in Latin letters; don't switch to Devanagari"
    detailed = bool(re.search(r"(?:detail|list|steps|bullet|विस्तार|कदम)", text, re.I))
    if len(draft.split()) > (230 if detailed else 110):
        return "Be concise: usually one to four natural sentences"
    if not detailed and re.search(r"(?m)^\s*(?:[-*]|\d+[.)])\s+", draft):
        return "Use a conversation, not a list or formal explanation"
    previous = [m.content for m in state.get("messages", []) if m.type == "ai"][-3:]
    normalize = lambda value: re.sub(r"\W+", " ", value.casefold()).strip()
    if any(len(draft.split()) >= 6 and SequenceMatcher(None, normalize(draft), normalize(old)).ratio() > .88 for old in previous):
        return "Do not repeat the earlier reply; respond to the new detail or leave some space"
    if len(previous) >= 2 and draft.count("?") and all("?" in old for old in previous[-2:]):
        return "Avoid another automatic follow-up question; let the user lead this turn"
    return ""


def check_reply(state, runtime: Runtime[TurnContext]):
    feedback = review_reply(state, runtime.context)
    return {"check_feedback": feedback, "retries": state.get("retries", 0) + bool(feedback)}


def route_after_check(state):
    if not state.get("check_feedback"):
        return "finalize"
    return "respond" if state.get("retries", 0) <= settings.max_checker_retries else "fallback"
