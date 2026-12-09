"""Per-process request rate limits.

Limits live in this process's memory: each worker enforces its own windows and
they reset on restart. They bound bursts and abuse cheaply. Durable daily cost
budgets are enforced separately by app.services.usage. Put the API behind a
proxy that forwards client addresses (`uvicorn --proxy-headers
--forwarded-allow-ips=<proxy>`) so per-address limits see real clients.
"""
import logging
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from hashlib import sha256

from fastapi import Depends, Request

from app.config import settings
from app.core.errors import RateLimitedError
from app.core.logging import log_event

logger = logging.getLogger(__name__)
PERIODS = {"second": 1.0, "minute": 60.0, "hour": 3600.0, "day": 86400.0}


@dataclass(frozen=True)
class Rule:
    limit: int
    period: float


def parse_rule(value: str) -> Rule | None:
    """Parse "<count>/<period>". "off" and a zero count disable the rule."""
    value = value.strip().lower()
    if value == "off":
        return None
    count, _, unit = value.partition("/")
    if not count.isdigit() or unit not in PERIODS:
        raise ValueError(f"Invalid rate limit rule: {value!r}")
    return Rule(int(count), PERIODS[unit]) if int(count) > 0 else None


class SlidingWindowLimiter:
    """Thread-safe sliding-window log with a bounded number of tracked keys."""

    def __init__(self, max_keys: int = 100_000, sweep_seconds: float = 300.0):
        self.max_keys = max_keys
        self.sweep_seconds = sweep_seconds
        self._windows: OrderedDict[str, tuple[float, deque[float]]] = OrderedDict()
        self._lock = threading.Lock()
        self._last_sweep = time.monotonic()

    def hit(self, key: str, rule: Rule, now: float | None = None) -> float | None:
        """Record one request. Return seconds to wait if the rule is exhausted, else None."""
        now = time.monotonic() if now is None else now
        with self._lock:
            entry = self._windows.get(key)
            if entry is None:
                entry = (rule.period, deque())
                self._windows[key] = entry
            else:
                self._windows.move_to_end(key)
            window = entry[1]
            while window and window[0] <= now - rule.period:
                window.popleft()
            if len(window) >= rule.limit:
                return max(window[0] + rule.period - now, 0.001)
            window.append(now)
            self._evict(now)
            return None

    def _evict(self, now: float) -> None:
        if now - self._last_sweep >= self.sweep_seconds or len(self._windows) > self.max_keys:
            self._last_sweep = now
            for key in [key for key, (period, window) in self._windows.items()
                        if not window or window[-1] <= now - period]:
                del self._windows[key]
        while len(self._windows) > self.max_keys:
            self._windows.popitem(last=False)

    def reset(self) -> None:
        with self._lock:
            self._windows.clear()


limiter = SlidingWindowLimiter()


def private_key(value: str) -> str:
    # Keep raw email addresses and account IDs out of process memory dumps.
    return sha256(value.encode()).hexdigest()[:32]


def enforce(name: str, key: str) -> None:
    """Apply the configured `rate_limit_<name>` rule to one key, raising 429 when exhausted."""
    if not settings.rate_limits_enabled:
        return
    rule = parse_rule(getattr(settings, f"rate_limit_{name}"))
    if rule is None:
        return
    retry_after = limiter.hit(f"{name}:{private_key(key)}", rule)
    if retry_after is not None:
        log_event(logger, "rate_limited", level=logging.WARNING, limit=name, retry_after=round(retry_after, 1))
        raise RateLimitedError(retry_after)


def client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def limit_by_ip(name: str):
    """Dependency applying a per-client-address rule, for routes used before sign-in."""
    async def dependency(request: Request) -> None:
        enforce(name, client_address(request))
    return Depends(dependency)
