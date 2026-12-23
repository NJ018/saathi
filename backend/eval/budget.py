"""A spending guard for live evals. Every HTTP request this process sends through httpx passes it, sync or
async, the Groq SDK's own retries included, and only chat completions to Groq are let through.

Before a request goes out, the guard reserves the most it could cost from Groq's documented limits: a
model's input and generated tokens together fit in its 131,072-token context window, so no request can be
billed more than 131,072 tokens at the output price, however its reasoning tokens are counted. A request is
sent only if that reservation still fits the budget and the request limit; otherwise it never leaves.

When the response reports its usage, the reservation is replaced by prompt tokens at the input price and
completion plus reasoning tokens at the output price. Counting reasoning on top of completion may count it
twice, but never too little. Cached input is priced as ordinary input. A timeout, an error or a response
without usage keeps the whole reservation.

Every reservation and result goes to a ledger file, written before the request is sent, so a trial run and
the full run share one budget. The ledger holds model names, sizes, token counts and costs, never message
text.
"""
import json
import os
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx

# Per million tokens, from Groq's model pages, read on 22 December 2026 (the pages carry no date).
PRICES = {
    "openai/gpt-oss-120b": {"input": 0.33, "output": 0.71},
    "openai/gpt-oss-safeguard-20b": {"input": 0.17, "output": 0.36},
}
CONTEXT_WINDOW = 131_072           # both models, from the same pages
GROQ_HOST = "api.groq.com"
CHAT_PATH = "/openai/v1/chat/completions"


class Refused(RuntimeError):
    """The guard kept a request from being sent."""


def most_a_request_costs(model: str) -> float:
    return CONTEXT_WINDOW * PRICES[model]["output"] / 1_000_000


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Budget:
    def __init__(self, path: Path, limit_usd: float, max_requests: int, run: str):
        self.path, self.run = Path(path), run
        self.lock = threading.Lock()
        if self.path.exists():
            self.ledger = json.loads(self.path.read_text())
            if (self.ledger["limit_usd"], self.ledger["max_requests"]) != (limit_usd, max_requests):
                raise SystemExit(f"{self.path} was started with ${self.ledger['limit_usd']} and "
                                 f"{self.ledger['max_requests']} requests; use the same limits or a new ledger")
        else:
            self.ledger = {"limit_usd": limit_usd, "max_requests": max_requests, "prices_per_million": PRICES,
                           "context_window": CONTEXT_WINDOW, "requests": [], "refused": [], "runs": []}
        self.ledger["runs"].append({"run": run, "started": now()})
        self.stopped = ""
        self._save()

    def _save(self) -> None:
        part = self.path.with_suffix(".part")
        part.write_text(json.dumps(self.ledger, indent=2))
        os.replace(part, self.path)

    @staticmethod
    def charge(entry: dict) -> float:
        return entry["reserved_usd"] if entry["cost_usd"] is None else entry["cost_usd"]

    def spent(self) -> float:
        """Reported costs, plus whole reservations for requests with no usage (or still in flight)."""
        return sum(self.charge(entry) for entry in self.ledger["requests"])

    def _refuse(self, model: str | None, reason: str, stop: bool = True):
        self.ledger["refused"].append({"run": self.run, "at": now(), "model": model, "reason": reason})
        if stop:
            self.stopped = self.stopped or reason
        self._save()
        raise Refused(reason)

    def reserve(self, request: httpx.Request) -> dict:
        with self.lock:
            if request.url.host != GROQ_HOST or request.url.path != CHAT_PATH or request.method != "POST":
                self._refuse(None, f"not a Groq chat completion: {request.method} {request.url.host}{request.url.path}")
            if self.stopped:
                self._refuse(None, self.stopped)
            try:
                body = json.loads(request.content)
            except (ValueError, httpx.RequestNotRead):
                self._refuse(None, "unreadable request body")
            model = body.get("model")
            if model not in PRICES:
                self._refuse(model, f"no price for model {model!r}")
            most_out = body.get("max_completion_tokens") or body.get("max_tokens")
            if not isinstance(most_out, int) or most_out <= 0:
                self._refuse(model, "the request sets no completion-token limit")
            if len(self.ledger["requests"]) >= self.ledger["max_requests"]:
                self._refuse(model, f"request limit of {self.ledger['max_requests']} reached")
            reserve = most_a_request_costs(model)
            if self.spent() + reserve > self.ledger["limit_usd"] + 1e-12:
                self._refuse(model, f"${self.ledger['limit_usd'] - self.spent():.4f} left, a request may cost ${reserve:.4f}")
            entry = {"n": len(self.ledger["requests"]) + 1, "run": self.run, "sent_at": now(), "model": model,
                     "body_bytes": len(request.content), "max_completion_tokens": most_out,
                     "reserved_usd": round(reserve, 6), "status": None, "error": None, "finish_reason": None,
                     "usage": None, "cost_usd": None}
            self.ledger["requests"].append(entry)
            self._save()
            return entry

    def settle(self, entry: dict, status: int | None = None, content: bytes | None = None, error: str | None = None) -> None:
        with self.lock:
            entry["status"], entry["error"] = status, error
            usage = None
            if status == 200 and content:
                try:
                    data = json.loads(content)
                    usage = data.get("usage")
                    entry["finish_reason"] = (data.get("choices") or [{}])[0].get("finish_reason")
                except ValueError:
                    usage = None
            if isinstance(usage, dict) and isinstance(usage.get("prompt_tokens"), int) and isinstance(usage.get("completion_tokens"), int):
                reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
                cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
                entry["usage"] = {"prompt_tokens": usage["prompt_tokens"], "completion_tokens": usage["completion_tokens"],
                                  "reasoning_tokens": reasoning, "cached_tokens": cached}
                price = PRICES[entry["model"]]
                cost = (usage["prompt_tokens"] * price["input"] + (usage["completion_tokens"] + reasoning) * price["output"]) / 1_000_000
                entry["cost_usd"] = round(cost, 6)
                if cost > entry["reserved_usd"]:
                    self.stopped = self.stopped or f"request {entry['n']} cost more than its reservation"
            if self.spent() > self.ledger["limit_usd"]:
                self.stopped = self.stopped or "the budget is used up"
            self._save()

    def summary(self) -> dict:
        requests = self.ledger["requests"]
        mine = [entry for entry in requests if entry["run"] == self.run]
        reported = [entry for entry in requests if entry["usage"]]

        def tokens(entries, kind):
            return sum(entry["usage"][kind] for entry in entries if entry["usage"])
        return {
            "limit_usd": self.ledger["limit_usd"], "max_requests": self.ledger["max_requests"],
            "requests_this_run": len(mine), "requests_all_runs": len(requests),
            "refused_this_run": [item["reason"] for item in self.ledger["refused"] if item["run"] == self.run],
            "without_usage": [entry["n"] for entry in requests if not entry["usage"]],
            "spent_usd_counted": round(self.spent(), 6),
            "spent_usd_reported_usage": round(sum(entry["cost_usd"] for entry in reported), 6),
            "tokens_all_runs": {kind: tokens(requests, kind) for kind in ("prompt_tokens", "completion_tokens", "reasoning_tokens", "cached_tokens")},
            "by_model": {model: sum(entry["model"] == model for entry in requests) for model in PRICES},
            "stopped": self.stopped,
        }


@contextmanager
def guarding(budget: Budget, send=None):
    """Route every httpx request in this process through `budget` until the block ends. `send` stands in for
    the network in tests."""
    sync_original = httpx.HTTPTransport.handle_request
    async_original = httpx.AsyncHTTPTransport.handle_async_request

    def handle_request(transport, request):
        entry = budget.reserve(request)
        try:
            response = send(request) if send else sync_original(transport, request)
            response.read()
        except BaseException as error:
            budget.settle(entry, error=type(error).__name__)
            raise
        budget.settle(entry, response.status_code, response.content)
        return response

    async def handle_async_request(transport, request):
        # Relax Together's stories ask the model with ainvoke; the same rules apply.
        entry = budget.reserve(request)
        try:
            response = send(request) if send else await async_original(transport, request)
            await response.aread()
        except BaseException as error:
            budget.settle(entry, error=type(error).__name__)
            raise
        budget.settle(entry, response.status_code, response.content)
        return response

    httpx.HTTPTransport.handle_request = handle_request
    httpx.AsyncHTTPTransport.handle_async_request = handle_async_request
    try:
        yield budget
    finally:
        httpx.HTTPTransport.handle_request = sync_original
        httpx.AsyncHTTPTransport.handle_async_request = async_original
