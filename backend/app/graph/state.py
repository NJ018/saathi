from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

class ChatState(TypedDict,total=False):
  messages: Annotated[list[AnyMessage],add_messages]
  
  persona: str
  persona_name: str
  user_name: str
  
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
  memory_consent: bool
  relevant_memories: list[dict]
  memory_candidates: list[dict]
  generation_failed: bool
