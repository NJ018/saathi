from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from groq import APIError as GroqAPIError
from groq import APITimeoutError as GroqTimeoutError
from elevenlabs.core.api_error import ApiError as ElevenLabsAPIError
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from sqlalchemy.engine import make_url

from app.api import account, auth, chat, diary, games, groups, internal, memories, moods, personas, profile, relax, usage, sessions as account_sessions
from app.config import settings
from app.core.errors import error_response, install_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import BodySizeLimitMiddleware, ErrorBoundaryMiddleware, RequestContextMiddleware
from app.db import session as database
from app.db.migrate import ensure_schema_current
from app.db.session import engine, init_db
from app.graph.builder import build_graph
from app.relax import content as relax_content
from app.services import diary as diary_service, moods as mood_service, relax as relax_service, stockfish, usage as usage_service

configure_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
  try:
    if settings.db_auto_migrate:
      await init_db()
    else:
      await ensure_schema_current()
    relax_content.load_all()
    async with database.SessionLocal() as db:
      await usage_service.prune_expired(db)
      await relax_service.prune_expired(db)
      await diary_service.prune_markers(db)
      await mood_service.prune_markers(db)
    async with AsyncExitStack() as stack:
      database_url = make_url(settings.database_url)
      if database_url.get_backend_name() == "sqlite":
        saver = await stack.enter_async_context(
          AsyncSqliteSaver.from_conn_string(settings.checkpoint_path)
        )
      elif database_url.get_backend_name() == "postgresql":
        checkpointer_url = database_url.set(drivername="postgresql")
        saver = await stack.enter_async_context(
          AsyncPostgresSaver.from_conn_string(
            checkpointer_url.render_as_string(hide_password=False)
          )
        )
      else:
        raise ValueError("DATABASE_URL must use SQLite or PostgreSQL")
      await saver.setup()
      app.state.graph= build_graph(checkpointer=saver)
      app.state.ephemeral_graph = build_graph()
      stockfish.check_installed()
      yield
  finally:
    await stockfish.pool.close()
    await engine.dispose()


app= FastAPI(title="Saathi", lifespan=lifespan)
install_error_handlers(app)


def provider_error(provider: str, status: int | None):
  # Do not expose provider bodies: they can contain credentials or user messages.
  if status in (401, 403):
    return error_response(502, f"{provider} authentication failed. Check its API key and account permissions.",
                          "provider_auth_failed")
  if status == 404:
    return error_response(502, f"{provider} model or voice is unavailable. Check the backend model and voice settings.",
                          "provider_unavailable")
  if status == 429:
    return error_response(503, f"{provider} usage limit reached. Check your quota or try again later.",
                          "provider_quota")
  return error_response(502, f"{provider} could not complete the request. Please try again later.", "provider_error")


@app.exception_handler(GroqAPIError)
async def groq_error_handler(request, error):
  if isinstance(error, GroqTimeoutError):
    return error_response(504, "Groq took too long to respond. Please try again.", "provider_timeout")
  return provider_error("Groq", getattr(error, "status_code", None))


@app.exception_handler(ElevenLabsAPIError)
async def elevenlabs_error_handler(request, error):
  return provider_error("ElevenLabs", error.status_code)


# add_middleware wraps the existing stack, so the first one added runs innermost.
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

app.include_router(auth.router)
app.include_router(account_sessions.router)
app.include_router(account.router)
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

@app.get("/health")
def health():
  return{"ok":True}
