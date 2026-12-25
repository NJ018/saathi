"""In-process conversation metrics: counts, latency, tokens and estimated provider cost.

Holds numbers and the checker's fixed rule names only, never message, transcript or
saved-detail content. Counters reset when the process restarts and are per worker;
the matching `chat_turn` log events are the durable record. Costs are estimates
from configured prices (`COST_*` settings) and are reported as null until a price
is configured.
"""
import logging
import threading
from collections import Counter, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from statistics import quantiles

from app.config import settings
from app.core.logging import log_event

logger = logging.getLogger(__name__)
LATENCY_SAMPLES = 500


@dataclass(frozen=True)
class TurnMetrics:
  route: str                 # text | voice | group
  outcome: str               # answered | crisis | replayed | fallback | failed:<code> | conflict
  latency_ms: int
  persona: str = ""          # history key, never content
  provider_calls: int = 0    # chat model requests, including checker retries
  provider_requests: int = 0  # HTTP requests sent, the SDK's retries included (Group Chats count them)
  checker_retries: int = 0
  checker_rules: tuple[str, ...] = ()  # names of the rules that sent drafts back (checker.RULES)
  fallback: bool = False
  salvaged: bool = False
  crisis: bool = False
  local_crisis: bool = False
  input_tokens: int = 0
  output_tokens: int = 0
  total_tokens: int = 0
  voice_notes: int = 0
  tts_characters: int = 0


class Metrics:
  def __init__(self):
    self._lock = threading.Lock()
    self.reset()

  def reset(self) -> None:
    with self._lock:
      self.started_at = datetime.now(timezone.utc)
      self.outcomes: Counter[str] = Counter()
      self.routes: Counter[str] = Counter()
      self.totals: Counter[str] = Counter()
      self.latencies: deque[int] = deque(maxlen=LATENCY_SAMPLES)
      self.checker_rules: Counter[str] = Counter()

  def record(self, turn: TurnMetrics) -> None:
    with self._lock:
      self.outcomes[turn.outcome] += 1
      self.routes[turn.route] += 1
      if turn.outcome not in {"conflict"}:
        self.latencies.append(turn.latency_ms)
      for name in ("provider_calls", "provider_requests", "checker_retries", "input_tokens", "output_tokens", "total_tokens",
                   "voice_notes", "tts_characters"):
        self.totals[name] += getattr(turn, name)
      for name in ("fallback", "salvaged", "crisis", "local_crisis"):
        self.totals[name] += int(getattr(turn, name))
      self.checker_rules.update(turn.checker_rules)
    log_event(logger, "chat_turn", **{**turn.__dict__, "checker_rules": list(turn.checker_rules)},
              estimated_cost_usd=round_cost(turn_cost(turn)))

  def snapshot(self) -> dict:
    with self._lock:
      outcomes, routes, totals = dict(self.outcomes), dict(self.routes), dict(self.totals)
      rules = dict(sorted(self.checker_rules.items()))
      latencies = sorted(self.latencies)
      started_at = self.started_at
    turns = sum(outcomes.values())
    generated = sum(count for outcome, count in outcomes.items() if outcome in {"answered", "fallback"})
    costs = estimated_costs(totals)
    return {
      "since": started_at.isoformat(timespec="seconds"),
      "scope": "this process since it started",
      "turns": turns,
      "routes": routes,
      "outcomes": outcomes,
      "latency_ms": latency_summary(latencies),
      "provider_calls": totals.get("provider_calls", 0),
      "provider_requests": totals.get("provider_requests", 0),
      "checker_retries": totals.get("checker_retries", 0),
      "checker_rules": rules,
      "replays": outcomes.get("replayed", 0),
      "conflicts": outcomes.get("conflict", 0),
      "fallbacks": totals.get("fallback", 0),
      "fallback_rate": round(totals.get("fallback", 0) / generated, 4) if generated else None,
      "salvaged_outputs": totals.get("salvaged", 0),
      "crisis_replies": totals.get("crisis", 0),
      "local_crisis_replies": totals.get("local_crisis", 0),
      "tokens": {"input": totals.get("input_tokens", 0), "output": totals.get("output_tokens", 0),
                 "total": totals.get("total_tokens", 0)},
      "voice_notes": totals.get("voice_notes", 0),
      "tts_characters": totals.get("tts_characters", 0),
      "estimated_cost_usd": costs,
    }


def latency_summary(values: list[int]) -> dict:
  if not values:
    return {"samples": 0, "p50": None, "p95": None, "max": None}
  if len(values) == 1:
    return {"samples": 1, "p50": values[0], "p95": values[0], "max": values[0]}
  cuts = quantiles(values, n=100, method="inclusive")
  return {"samples": len(values), "p50": round(cuts[49]), "p95": round(cuts[94]), "max": values[-1]}


def price(value: float, quantity: float, per: float) -> float | None:
  return value * quantity / per if value > 0 else None


def estimated_costs(totals: dict) -> dict:
  parts = {
    "groq_chat": sum_known(price(settings.cost_groq_input_per_million, totals.get("input_tokens", 0), 1_000_000),
                           price(settings.cost_groq_output_per_million, totals.get("output_tokens", 0), 1_000_000)),
    "groq_transcription": price(settings.cost_groq_per_voice_note, totals.get("voice_notes", 0), 1),
    "elevenlabs_speech": price(settings.cost_elevenlabs_per_thousand_characters, totals.get("tts_characters", 0), 1_000),
  }
  total = sum_known(*parts.values())
  return {**{key: round_cost(value) for key, value in parts.items()}, "total": round_cost(total)}


def turn_cost(turn: TurnMetrics) -> float | None:
  return estimated_costs({"input_tokens": turn.input_tokens, "output_tokens": turn.output_tokens,
                          "voice_notes": turn.voice_notes, "tts_characters": turn.tts_characters})["total"]


def sum_known(*values: float | None) -> float | None:
  known = [value for value in values if value is not None]
  return sum(known) if known else None


def round_cost(value: float | None) -> float | None:
  return round(value, 6) if value is not None else None


metrics = Metrics()
