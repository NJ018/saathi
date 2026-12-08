from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings
from app.db.models import Base

engine= create_async_engine(settings.database_url)
SessionLocal= async_sessionmaker(engine,expire_on_commit=False)

ADDED_COLUMNS = {
  "users": {
    "age": "INTEGER",
    "gender": "VARCHAR(16)",
    "preferred_language": "VARCHAR(16)",
    "hindi_address": "VARCHAR(16)",
  },
  "saved_memories": {"is_shared": "BOOLEAN NOT NULL DEFAULT FALSE"},
}


async def init_db()->None:
  async with engine.begin() as conn:
    tables = await conn.run_sync(lambda connection: inspect(connection).get_table_names())
    if "usuage_events" in tables and "usage_events" not in tables:
      # Keep existing events when upgrading from the original misspelled table.
      await conn.execute(text("ALTER TABLE usuage_events RENAME TO usage_events"))
    await conn.run_sync(Base.metadata.create_all)
    for table, additions in ADDED_COLUMNS.items():
      existing = await conn.run_sync(lambda connection: {
        column["name"] for column in inspect(connection).get_columns(table)
      })
      for column in additions.keys() - existing:
        if_missing = "IF NOT EXISTS " if conn.dialect.name == "postgresql" else ""
        await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {if_missing}{column} {additions[column]}"))
