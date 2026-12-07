import random
import re

from app.graph.state import ChatState

VOICE_PERSONAS = {"friend", "sibling", "parent", "partner"}
COMFORT_STRATEGIES = {"reflection", "affirmation", "self_disclosure"}
VOICE_CHANCE = 0.35

VOICE_TERMS = r"(?:voice[ -]?(?:note|message|reply)s?|audio(?:[ -]?(?:note|message|reply)s?)?|वॉइस\s*(?:नोट|मैसेज)|आवाज़ में|आवाज में)"


def wants_voice_note(text: str) -> bool:
  text = text.casefold().replace("’", "'")
  if not re.search(VOICE_TERMS, text):
    return False
  # An explicit opt-out must not be interpreted as a request for audio.
  if re.search(r"\b(?:don't|do not|never|stop)\b.{0,35}" + VOICE_TERMS, text):
    return False
  if re.search(r"\b(?:no|without)\s+" + VOICE_TERMS, text):
    return False
  if re.search(r"(?:nahi|nahin|mat|नहीं|मत)\s*(?:chahiye|bhej|भेज|चाहिए)", text):
    return False
  if re.fullmatch(r"\s*(?:please\s+)?" + VOICE_TERMS + r"(?:\s+please)?[.!?\s]*", text):
    return True
  return bool(re.search(
    r"\b(?:send|give|record|want|need|prefer|reply|respond|speak|say|please|pls|bhejo|bhej|chahiye|sunao|bolo)\b"
    r"|(?:भेजो|भेज|चाहिए|सुनाओ|बोलो|जवाब)", text
  ))


def should_send_voice(persona: str, strategy: str, reply: str, roll: float, *, requested: bool = False) -> bool:
  if persona not in VOICE_PERSONAS:
    return False
  if requested:
    return True
  words= len(reply.split())
  return (
    strategy in COMFORT_STRATEGIES
    and 8<= words <= 80
    and roll< VOICE_CHANCE
  )
  
def decide_voice(state: ChatState) -> dict:
  if state.get("crisis"):
    return {"send_as_voice": False}
  reply= state["messages"][-1].content
  voice= should_send_voice(
    state.get("persona",""), state.get("strategy",""),reply,random.random(),
    requested=state.get("voice_requested", False),
  )
  return {"send_as_voice":voice}
