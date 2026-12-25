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
  # Names of the checker rules that sent this turn's drafts back, in order (checker.RULES; never content).
  checker_rules: list[str]
  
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
  # Per-turn metrics, reset with each turn's input.
  provider_calls: int
  input_tokens: int
  output_tokens: int
  used_fallback: bool
  salvaged_output: bool
  # A Would You Rather choice made in this turn's reply: "A", "B" or None.
  selected_option: str | None
  # A game move proposed in this turn's reply (TurnContext.action): its own keys, or None.
  game_action: dict | None
  # Persisted across turns in checkpointed chats: the last three tentative
  # assessments (no message text), used for continuity, never shown to users.
  context_trail: list[dict]
