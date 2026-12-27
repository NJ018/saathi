"""A cap on requests calling a provider at once (docs/DEPLOYMENT.md#provider-concurrency).

Daily budgets bound what a day can cost; this bounds what runs at the same moment, so a burst queues briefly
instead of opening dozens of Groq calls (and as many waiting requests' worth of memory) together. The backend runs
one Uvicorn worker, so this process-wide count is the deployment's cap.

A request holds one place for its whole provider work: a chat turn's safety check, reply and checker, a group
turn, a written story, a voice note's transcription. It waits at most PROVIDER_QUEUE_SECONDS for a place, then
answers 503 `busy` with Retry-After; its caller gives back the budget it reserved. Only counts are recorded.
"""
import asyncio
import logging
import threading
import weakref
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from app.config import settings
from app.core.errors import AppError
from app.core.logging import log_event

logger = logging.getLogger(__name__)
RETRY_AFTER_SECONDS = 10


class ProviderBusyError(AppError):
    status_code = 503
    code = "busy"
    detail = "Companions are busy right now. Try again in a moment."


@dataclass
class _Gate:
    condition: asyncio.Condition = field(default_factory=asyncio.Condition)
    active: int = 0
    waiting: int = 0


_gates: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _Gate]" = weakref.WeakKeyDictionary()
_counts_lock = threading.Lock()
_busy_refusals = 0


def _gate() -> _Gate:
    loop = asyncio.get_running_loop()
    gate = _gates.get(loop)
    if gate is None:
        gate = _gates[loop] = _Gate()
    return gate


def _has_room(gate: _Gate) -> bool:
    return gate.active < settings.provider_max_concurrency


@asynccontextmanager
async def provider_slot(kind: str):
    """Hold one place while calling a provider. `kind` (chat, group, story, voice) is logged, never content."""
    global _busy_refusals
    gate = _gate()
    async with gate.condition:
        if not _has_room(gate):
            gate.waiting += 1
            try:
                await asyncio.wait_for(gate.condition.wait_for(lambda: _has_room(gate)),
                                       settings.provider_queue_seconds)
            except TimeoutError:
                with _counts_lock:
                    _busy_refusals += 1
                log_event(logger, "provider_busy", level=logging.WARNING, kind=kind, active=gate.active,
                          waiting=gate.waiting - 1, limit=settings.provider_max_concurrency)
                raise ProviderBusyError(headers={"Retry-After": str(RETRY_AFTER_SECONDS)}) from None
            finally:
                gate.waiting -= 1
        gate.active += 1
    try:
        yield
    finally:
        async with gate.condition:
            gate.active -= 1
            gate.condition.notify_all()


def snapshot() -> dict:
    """For the operator's metrics: places in use and waiting in this event loop, and refusals since start."""
    try:
        gate = _gates.get(asyncio.get_running_loop())
    except RuntimeError:
        gate = None
    with _counts_lock:
        refusals = _busy_refusals
    return {"limit": settings.provider_max_concurrency, "active": gate.active if gate else 0,
            "waiting": gate.waiting if gate else 0, "busy_refusals": refusals}


def reset() -> None:
    """Tests only: forget every gate and count."""
    global _busy_refusals
    _gates.clear()
    with _counts_lock:
        _busy_refusals = 0
