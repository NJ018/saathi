from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings
from app.db.models import Base

engine= create_async_engine(settings.database_url)
SessionLocal= async_sessionmaker(engine,expire_on_commit=False)

async def init_db()->None:
  async with engine.begin() as conn:
    tables = await conn.run_sync(lambda connection: inspect(connection).get_table_names())
    if "usuage_events" in tables and "usage_events" not in tables:
      # Keep existing events when upgrading from the original misspelled table.
      await conn.execute(text("ALTER TABLE usuage_events RENAME TO usage_events"))
    await conn.run_sync(Base.metadata.create_all)
