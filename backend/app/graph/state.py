from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

class ChatState(TypedDict,total=False):
  messages: Annotated[list[AnyMessage],add_messages]
  
  persona: str
  
  crisis: bool
  emotion: str
  topic: str
  strategy: str
  
  draft: str
  check_feedback: str
  retries: int
  
  send_as_voice: bool
  voice_requested: bool
  intensity: float
  confidence: float
  intent: str
  language: str
  memory_candidates: list[dict]
  generation_failed: bool
  # Model tokens reported by the provider during this turn, for usage budgets.
  provider_tokens: int
