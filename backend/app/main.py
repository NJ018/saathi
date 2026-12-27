import logging
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from groq import APIError as GroqAPIError
from groq import APITimeoutError as GroqTimeoutError
from elevenlabs.core.api_error import ApiError as ElevenLabsAPIError

from app.api import account, account_deletion, auth, chat, health, conversations as conversation_context, diary, games, groups, internal, memories, moods, personas, profile, relax, usage, sessions as account_sessions
from app.config import settings
from app.core.errors import error_response, install_error_handlers
from app.core.logging import configure_logging, log_event
from app.core.middleware import (BodySizeLimitMiddleware, ErrorBoundaryMiddleware, IntegrityGateMiddleware,
                                 RequestContextMiddleware, SecurityHeadersMiddleware)
from app import deployment
from app.db import fence, session as database
from app.db.migrate import ensure_schema_current
from app.db.session import engine, init_db
from app.graph.builder import build_graph
from app.graph.fenced_saver import open_saver
from app.llm import spend_blocked
from app.relax import content as relax_content
from app.services.ledger_guard import guard as ledger_guard
from app.services import account_deletion as deletion_service, conversations, diary as diary_service, moods as mood_service, relax as relax_service, stockfish, usage as usage_service

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
  try:
    # Staging and production refuse unsafe settings before touching the database (app.deployment).
    deployment.enforce()
    if settings.db_auto_migrate:
      await init_db()
    else:
      await ensure_schema_current()
    # A protected deployment won't serve without its verified deletion ledger, or with a database restored from a
    # backup that has forgotten deletions the ledger accepted (app.services.ledger_guard).
    await ledger_guard.startup()
    relax_content.load_all()
    # Startup routines write for every account: operator work, outside any account's fence.
    with fence.lifted():
      async with database.SessionLocal() as db:
        await usage_service.prune_expired(db)
        await relax_service.prune_expired(db)
        await diary_service.prune_markers(db)
        await mood_service.prune_markers(db)
    async with AsyncExitStack() as stack:
      # Every checkpoint write is fenced by the conversation registry (app.graph.fenced_saver).
      # Staging and production only check the checkpoint schema: `python -m app.db.migrate` provisions it.
      saver = await stack.enter_async_context(open_saver(settings.database_url, settings.checkpoint_path,
                                                         setup=not deployment.protected_environment()))
      # Conversations from before the registry existed become generation 1. Inserts only.
      await conversations.adopt(saver)
      app.state.saver = saver
      app.state.graph= build_graph(checkpointer=saver)
      app.state.ephemeral_graph = build_graph()
      stockfish.check_installed()
      # Account deletions, and purging deleted conversations' checkpoints (app.services.account_deletion).
      worker = app.state.deletion_worker = deletion_service.DeletionWorker(saver)
      if settings.account_deletion_worker_enabled:
        worker.start()
        stack.push_async_callback(worker.stop)
      # Re-verifies the ledger while serving; a failure stops private requests (app.core.middleware).
      ledger_guard.start()
      stack.push_async_callback(ledger_guard.stop)
      ready = deletion_service.availability()
      if not ready.available:
        log_event(logger, "account_deletion_unavailable", reasons=",".join(ready.reasons))
      yield
  finally:
    await stockfish.pool.close()
    await engine.dispose()


app= FastAPI(title="JoySide AI", description="The API behind JoySide AI, an AI companion platform.", lifespan=lifespan)
install_error_handlers(app)


PROVIDER_MESSAGES = {
  "ai_paused": "Companion replies are paused for now. Everything else in JoySide AI still works. Try again later.",
  "provider_auth_failed": "Companion replies aren’t available right now. Try again later.",
  "provider_unavailable": "Companion replies aren’t available right now. Try again later.",
  "provider_quota": "Companions are getting a lot of messages right now. Try again in a minute.",
  "provider_error": "Companions couldn’t reply just now. Try again.",
  "provider_timeout": "Companions took too long to reply. Try again.",
}


def provider_error(provider: str, status: int | None, *, paused: bool = False):
  """Plain words for people; what the operator must fix goes to the log (docs/DEPLOYMENT.md#monitoring). Never a
  provider's body: it can hold credentials or users' messages."""
  if paused:     # spend_blocked() has told the operator
    return error_response(503, PROVIDER_MESSAGES["ai_paused"], "ai_paused")
  if status in (401, 403):
    log_event(logger, "provider_auth_failed", level=logging.CRITICAL, provider=provider, status=status)
    return error_response(502, PROVIDER_MESSAGES["provider_auth_failed"], "provider_auth_failed")
  if status == 404:
    log_event(logger, "provider_unavailable", level=logging.ERROR, provider=provider)
    return error_response(502, PROVIDER_MESSAGES["provider_unavailable"], "provider_unavailable")
  if status == 429:
    log_event(logger, "provider_quota", level=logging.WARNING, provider=provider)
    return error_response(503, PROVIDER_MESSAGES["provider_quota"], "provider_quota", headers={"Retry-After": "60"})
  log_event(logger, "provider_error", level=logging.WARNING, provider=provider, status=status)
  return error_response(502, PROVIDER_MESSAGES["provider_error"], "provider_error")


@app.exception_handler(GroqAPIError)
async def groq_error_handler(request, error):
  if isinstance(error, GroqTimeoutError):
    return error_response(504, PROVIDER_MESSAGES["provider_timeout"], "provider_timeout")
  return provider_error("Groq", getattr(error, "status_code", None), paused=spend_blocked(error))


@app.exception_handler(ElevenLabsAPIError)
async def elevenlabs_error_handler(request, error):
  return provider_error("ElevenLabs", error.status_code)


# add_middleware wraps the existing stack, so the first one added runs innermost.
app.add_middleware(IntegrityGateMiddleware)
app.add_middleware(BodySizeLimitMiddleware)
app.add_middleware(ErrorBoundaryMiddleware)
app.add_middleware(
  CORSMiddleware,
  allow_origins= settings.cors_origins,
  allow_credentials=True,
  allow_methods=["*"],
  allow_headers=["*"],
  expose_headers=["X-Request-ID", "Retry-After"],
)

PRIVATE_PREFIXES = {"account", "auth", "chat", "diary", "games", "groups", "internal", "memories", "moods", "profile", "relax", "usage"}


@app.middleware("http")
async def prevent_private_response_caching(request, call_next):
  response = await call_next(request)
  # A route may allow the browser alone to keep a copy ("private"), as a group's picture does.
  if (request.url.path.split("/")[1] in PRIVATE_PREFIXES
      and not response.headers.get("Cache-Control", "").startswith("private")):
    response.headers["Cache-Control"] = "no-store"
  return response


app.add_middleware(RequestContextMiddleware)
app.add_middleware(SecurityHeadersMiddleware)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(account_sessions.router)
app.include_router(account.router)
app.include_router(account_deletion.router)
app.include_router(conversation_context.router)
app.include_router(chat.router)
app.include_router(personas.router)
app.include_router(memories.router)
app.include_router(profile.router)
app.include_router(usage.router)
app.include_router(internal.router)
app.include_router(games.router)
app.include_router(groups.router)
app.include_router(relax.router)
app.include_router(diary.router)
app.include_router(moods.router)
