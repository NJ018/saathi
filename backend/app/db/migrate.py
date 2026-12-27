"""Apply versioned schema migrations.

Startup calls `migrate_database()` when DB_AUTO_MIGRATE is true (the default).
To migrate as a separate deploy step, set DB_AUTO_MIGRATE=false and run
`python -m app.db.migrate` from backend/ before starting the API.
"""
import asyncio
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from app.db import fence, session as database

MIGRATIONS = Path(__file__).with_name("migrations")


def alembic_config(connection=None) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    if connection is not None:
        config.attributes["connection"] = connection
    return config


def head_revision() -> str:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


async def migrate_database() -> None:
    """Upgrade the application tables to the latest revision in one transaction."""
    with fence.lifted():
        async with database.engine.begin() as connection:
            await connection.run_sync(lambda sync: command.upgrade(alembic_config(sync), "head"))


async def current_revision() -> str | None:
    async with database.engine.connect() as connection:
        return await connection.run_sync(lambda sync: MigrationContext.configure(sync).get_current_revision())


async def ensure_schema_current() -> None:
    """Refuse to serve against a schema that a deploy step has not migrated."""
    current, head = await current_revision(), head_revision()
    if current != head:
        raise RuntimeError(
            f"Database schema is at {current or 'no revision'}, expected {head}. "
            "Run `python -m app.db.migrate` from backend/ before starting the API."
        )


async def provision_checkpoints() -> None:
    """LangGraph's own checkpoint tables, created or upgraded by its saver. Part of the migration step, so that
    staging and production startup never change a schema (app.main)."""
    from app.config import settings
    from app.graph.fenced_saver import open_saver
    with fence.lifted():
        async with open_saver(settings.database_url, settings.checkpoint_path, setup=True):
            pass


async def _main() -> None:
    try:
        await migrate_database()
        print(f"Database schema is at {await current_revision()}.")
        await provision_checkpoints()
        print("Checkpoint schema is ready.")
    finally:
        await database.engine.dispose()


if __name__ == "__main__":
    from app.core.logging import configure_logging

    configure_logging(log_format="text")
    asyncio.run(_main())
