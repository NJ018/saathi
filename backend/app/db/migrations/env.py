"""Alembic environment for JoySide AI's application tables.

Runs against a connection passed by app.db.migrate (startup and `python -m
app.db.migrate`) or, from the `alembic` CLI, against DATABASE_URL. LangGraph owns
its checkpoint tables, so they are excluded from comparison and autogenerate.
"""
import asyncio
import logging

from alembic import context
from sqlalchemy import pool, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.db import fence
from app.db.models import Base

config = context.config
target_metadata = Base.metadata
# Serializes concurrent PostgreSQL migrations from several workers or deploys.
ADVISORY_LOCK_KEY = 7_365_241_901
LANGGRAPH_TABLES = {
    "checkpoints", "writes", "checkpoint_migrations", "checkpoint_blobs", "checkpoint_writes",
}


def include_object(_object, name, type_, _reflected, _compare_to) -> bool:
    return not (type_ == "table" and name in LANGGRAPH_TABLES)


def run_migrations(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_object=include_object,
        render_as_batch=connection.dialect.name == "sqlite",
        compare_type=True,
    )
    # Migrations may rewrite any account's rows: an operator action, not a request.
    with fence.lifted(), context.begin_transaction():
        if connection.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": ADVISORY_LOCK_KEY})
        context.run_migrations()


async def run_with_engine() -> None:
    engine = create_async_engine(settings.database_url, poolclass=pool.NullPool)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline SQL generation is not supported: revision 0001 inspects the live schema.")

shared_connection = config.attributes.get("connection")
if shared_connection is not None:
    run_migrations(shared_connection)
else:
    if not logging.getLogger().handlers:
        from app.core.logging import configure_logging
        configure_logging(log_format="text")
    asyncio.run(run_with_engine())
