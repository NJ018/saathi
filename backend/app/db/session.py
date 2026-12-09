from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings

engine= create_async_engine(settings.database_url)
SessionLocal= async_sessionmaker(engine,expire_on_commit=False)


async def init_db()->None:
  """Bring the application tables to the latest Alembic revision.

  Revision 0001 performs the earlier startup upgrade (rename `usuage_events` and
  add missing profile and sharing columns), so existing databases keep their rows.
  """
  from app.db.migrate import migrate_database
  await migrate_database()
