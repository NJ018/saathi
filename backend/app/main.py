from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy.engine import make_url

from app.api import chat, personas
from app.config import settings
from app.db.session import engine, init_db
from app.graph.builder import build_graph

@asynccontextmanager
async def lifespan(app: FastAPI):
  checkpointer_url= make_url(settings.database_url).set(drivername="postgresql")
  try:
    await init_db()
    async with AsyncPostgresSaver.from_conn_string(
      checkpointer_url.render_as_string(hide_password=False)
    ) as saver:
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