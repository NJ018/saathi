"""Request and response bodies for /chat and /chat/voice."""
import json
from typing import Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError, field_validator

from app.config import settings
from app.core.errors import AppError

VoiceMode = Literal["auto", "companion", "default", "text"]
TURN_ID_PATTERN = r"^$|^[A-Za-z0-9_-]{8,64}$"
HISTORY_ITEMS = 24
HISTORY_ITEM_CHARS = 2_000
HISTORY_TOTAL_CHARS = 6_000


class HistoryTurn(BaseModel):
  """One earlier turn of a temporary chat, sent by the user's own device."""
  role: Literal["user", "assistant"]
  text: str = Field(min_length=1, max_length=HISTORY_ITEM_CHARS)


def bounded_history(items: list[HistoryTurn]) -> tuple[dict, ...]:
  """Keep the newest turns that fit the character budget, oldest first."""
  kept, used = [], 0
  for item in reversed(items):
    text = item.text.strip()
    if not text:
      continue
    if used + len(text) > HISTORY_TOTAL_CHARS:
      break
    kept.append({"role": item.role, "text": text})
    used += len(text)
  return tuple(reversed(kept))


HISTORY_ADAPTER = TypeAdapter(list[HistoryTurn])


def parse_history_field(value: str) -> list[HistoryTurn]:
  """Parse the JSON `history` form field of a voice turn."""
  if not value.strip():
    return []
  try:
    items = HISTORY_ADAPTER.validate_python(json.loads(value))
  except (ValueError, ValidationError):
    raise AppError("The conversation history sent with this voice note is invalid.",
                   code="validation_error", status_code=422) from None
  if len(items) > HISTORY_ITEMS:
    raise AppError(f"Send at most {HISTORY_ITEMS} earlier messages.", code="validation_error", status_code=422)
  return items


class ChatRequest(BaseModel):
  persona: str = Field(max_length=64)
  message: str
  conversation_id: str = Field(default="", max_length=200)
  remember: bool = True
  voice_replies: bool = True
  save_details: bool = False
  # Client-generated id for this turn. Retrying with the same id never creates a
  # second turn: a saved conversation returns the reply it already produced.
  turn_id: str = Field(default="", pattern=TURN_ID_PATTERN)
  # Earlier turns of a temporary chat (remember=false), which has no server
  # checkpoint. Ignored for saved conversations.
  history: list[HistoryTurn] = Field(default_factory=list, max_length=HISTORY_ITEMS)
  # The server-context generation this saved conversation continues, as the last reply gave it. Leaving it
  # out means 1, which is what every conversation from before generations has.
  context_generation: int | None = Field(default=None, ge=1)

  @field_validator("message")
  @classmethod
  def bounded_message(cls, value: str) -> str:
    if not value.strip():
      raise ValueError("Write a message before sending.")
    if len(value) > settings.max_message_chars:
      raise ValueError(f"Messages can be up to {settings.max_message_chars:,} characters.")
    return value


class ChatResponse(BaseModel):
  reply: str
  crisis: bool = False
  audio_b64: str | None = None
  transcript: str | None = None
  ai_notice: str | None = None
  # True when this answers a retried turn_id with the reply already produced.
  replayed: bool = False
  # True when the user's message asked the companion to forget something or not to remember it, so the
  # browser can point to where saved details are removed. Nothing is deleted through chat.
  forget_request: bool = False
  # A saved conversation's server-context generation, for the browser to send with its next turn.
  context_generation: int | None = None
