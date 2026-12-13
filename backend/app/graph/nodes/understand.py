"""Validated internal assessment returned with the reply in the SAME model call."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Strategy = Literal["question", "restatement", "reflection", "self_disclosure", "affirmation", "suggestion", "information", "other"]
Emotion = Literal["sadness", "happiness", "anger", "frustration", "loneliness", "anxiety", "excitement", "disappointment", "confusion", "neutral", "mixed"]
Intent = Literal["venting", "advice", "comfort", "motivation", "casual", "reassurance", "celebration", "information"]


class MemoryCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["preference", "goal", "event"]
    quote: str = Field(min_length=4, max_length=200, description="Exact, short quote from the latest user message only. No inference.")


class Understanding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    emotion: Emotion = "neutral"
    intensity: float = Field(default=0.3, ge=0, le=1)
    confidence: float = Field(default=0.5, ge=0, le=1)
    intent: Intent = "casual"
    language: Literal["english", "hindi", "hinglish", "other"] = "english"
    topic: str = Field(default="unclear", max_length=100)
    strategy: Strategy = "other"


class CompanionTurn(Understanding):
    crisis: bool
    reply: str = Field(min_length=1, max_length=2400)
    memories: list[MemoryCandidate] = Field(default_factory=list, max_length=2)
    # Only when the turn is a Would You Rather choice: the option the reply explains.
    selected_option: Literal["A", "B"] | None = None
