import random

from app.graph.state import ChatState

VOICE_PERSONAS = {"friend", "sibling", "parent", "partner"}
COMFORT_STRATEGIES = {"reflection", "affirmation", "self_disclosure"}
VOICE_CHANCE = 0.35

def should_send_voice(persona: str, strategy: str, reply: str, roll: float) -> bool:
  words= len(reply.split())
  return (
    persona in VOICE_PERSONAS
    and strategy in COMFORT_STRATEGIES
    and 8<= words <= 80
    and roll< VOICE_CHANCE
  )
  
def decide_voice(state: ChatState) -> dict:
  reply= state["messages"][-1].content
  voice= should_send_voice(
    state.get("persona",""), state.get("strategy",""),reply,random.random()
  )
  return {"send_as_voice":voice}