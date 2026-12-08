from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from groq import APIError as GroqAPIError
from elevenlabs.core.api_error import ApiError as ElevenLabsAPIError
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from sqlalchemy.engine import make_url

from app.api import auth, chat, memories, personas, profile
from app.config import settings
from app.db.session import engine, init_db
from app.graph.builder import build_graph

@asynccontextmanager
async def lifespan(app: FastAPI):
  try:
    await init_db()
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
      yield
  finally:
    await engine.dispose()
    

app= FastAPI(title="Saathi", lifespan=lifespan)


def provider_error(provider: str, status: int | None) -> JSONResponse:
  # Do not expose provider bodies: they can contain credentials or user messages.
  if status in (401, 403):
    detail = f"{provider} authentication failed. Check its API key and account permissions."
  elif status == 404:
    detail = f"{provider} model or voice is unavailable. Check the backend model and voice settings."
  elif status == 429:
    return JSONResponse(status_code=503, content={
      "detail": f"{provider} usage limit reached. Check your quota or try again later."
    })
  else:
    detail = f"{provider} could not complete the request. Please try again later."
  return JSONResponse(status_code=502, content={"detail": detail})


@app.exception_handler(GroqAPIError)
async def groq_error_handler(request, error):
  return provider_error("Groq", getattr(error, "status_code", None))


@app.exception_handler(ElevenLabsAPIError)
async def elevenlabs_error_handler(request, error):
  return provider_error("ElevenLabs", error.status_code)

app.add_middleware(
  CORSMiddleware,
  allow_origins= settings.cors_origins,
  allow_credentials=True,
  allow_methods=["*"],
  allow_headers=["*"]
)

@app.middleware("http")
async def prevent_private_response_caching(request, call_next):
  response = await call_next(request)
  if request.url.path.split("/")[1] in {"auth", "chat", "memories", "profile"}:
    response.headers["Cache-Control"] = "no-store"
  return response


app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(personas.router)
app.include_router(memories.router)
app.include_router(profile.router)

@app.get("/health")
def health():
  return{"ok":True}
