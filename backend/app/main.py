from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from sqlalchemy.engine import make_url

from app.api import chat, personas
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
      yield
  finally:
    await engine.dispose()
    

app= FastAPI(title="Saathi", lifespan=lifespan)

app.add_middleware(
  CORSMiddleware,
  allow_origins= settings.cors_origins,
  allow_methods=["*"],
  allow_headers=["*"]
)

app.include_router(chat.router)
app.include_router(personas.router)

@app.get("/health")
def health():
  return{"ok":True}
