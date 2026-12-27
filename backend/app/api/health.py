"""Liveness and readiness (docs/DEPLOYMENT.md#health-checks).

* `GET /health` and `GET /health/live`: the process is up. Nothing else is touched.
* `GET /health/ready`: whether this backend can serve, checked within bounded timeouts: the database answers,
  its schema is at the latest revision, the checkpoint store answers, the deletion ledger is verified (where
  the deployment is protected) and the Stockfish binary is present (where required). 200 `{"status": "ready"}`
  or 503 `{"status": "not_ready", "failing": [...]}` with check names only, never paths, versions or errors;
  the details are in the logs. Probes make no model call, send no email, start no search, write nothing and
  share one result per two seconds, so a flood of them can't exhaust the database's connections.
"""
import asyncio
import logging
import os
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.logging import log_event
from app.db import session as database
from app.db.migrate import head_revision
from app.deployment import protected_environment
from app.graph import checkpoint_store
from app.services import stockfish
from app.services.ledger_guard import guard

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])

CHECK_SECONDS = 2.0
CACHE_SECONDS = 2.0
NO_STORE = {"Cache-Control": "no-store"}

_cache: tuple[float, list[str]] | None = None
_lock = asyncio.Lock()


@router.get("/health")
@router.get("/health/live")
def live():
    return JSONResponse({"ok": True}, headers=NO_STORE)


async def _database() -> list[str]:
    async with database.engine.connect() as connection:
        revision = (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar()
    return [] if revision == head_revision() else ["schema"]


async def _checkpoints(request: Request) -> None:
    saver = getattr(request.app.state, "saver", None)
    if saver is None:
        raise RuntimeError("no saver")
    await checkpoint_store.ping(saver)


def _stockfish() -> bool:
    binary = stockfish.find_binary()
    return binary is not None and os.access(binary, os.X_OK)


async def _run(request: Request) -> list[str]:
    failing: list[str] = []
    try:
        failing += await asyncio.wait_for(_database(), CHECK_SECONDS)
    except Exception as error:
        failing.append("database")
        log_event(logger, "readiness_failed", level=logging.WARNING, check="database", reason=type(error).__name__)
    try:
        await asyncio.wait_for(_checkpoints(request), CHECK_SECONDS)
    except Exception as error:
        failing.append("checkpoints")
        log_event(logger, "readiness_failed", level=logging.WARNING, check="checkpoints", reason=type(error).__name__)
    if guard.protected or protected_environment():
        if not await guard.ensure_fresh(CHECK_SECONDS):
            failing.append("ledger")
    if protected_environment() and not _stockfish():
        failing.append("stockfish")
    return failing


@router.get("/health/ready")
async def ready(request: Request):
    global _cache
    async with _lock:
        if _cache is None or time.monotonic() - _cache[0] > CACHE_SECONDS:
            _cache = (time.monotonic(), await _run(request))
        failing = _cache[1]
    if failing:
        return JSONResponse({"status": "not_ready", "failing": failing}, status_code=503, headers=NO_STORE)
    return JSONResponse({"status": "ready"}, headers=NO_STORE)


def reset() -> None:
    """For tests: forget the shared result."""
    global _cache
    _cache = None
