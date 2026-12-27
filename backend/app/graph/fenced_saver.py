"""LangGraph checkpoint savers whose every write is fenced by the conversation registry.

`aput` (a checkpoint) and `aput_writes` (pending writes) run inside app.services.conversations.fenced_write:
an application-database transaction that locks the conversation's row for its live, undeleted generation and
checks the account's deletion fence, and stays open until the saver has written. A deletion waits for that
write and every later one is refused, so nothing reaches a deleted generation. Writes that would bypass the
fence (synchronous ones, copying a thread) are refused. Deleting, pruning and reading are the savers' own.
"""
from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from sqlalchemy.engine import make_url

from app.services.conversations import UnfencedCheckpoint, fenced_write


class FencedSaver:
    async def aput(self, config, *args, **kwargs):
        async with fenced_write(config):
            return await super().aput(config, *args, **kwargs)

    async def aput_writes(self, config, *args, **kwargs):
        async with fenced_write(config):
            return await super().aput_writes(config, *args, **kwargs)

    def put(self, *args, **kwargs):
        raise UnfencedCheckpoint("synchronous checkpoint writes aren't fenced")

    def put_writes(self, *args, **kwargs):
        raise UnfencedCheckpoint("synchronous checkpoint writes aren't fenced")

    def copy_thread(self, *args, **kwargs):
        raise UnfencedCheckpoint("copying a thread isn't fenced")

    async def acopy_thread(self, *args, **kwargs):
        raise UnfencedCheckpoint("copying a thread isn't fenced")


class FencedSqliteSaver(FencedSaver, AsyncSqliteSaver):
    pass


class FencedPostgresSaver(FencedSaver, AsyncPostgresSaver):
    pass


@asynccontextmanager
async def open_saver(database_url: str, checkpoint_path: str, *, setup: bool = True):
    """The fenced saver for this deployment's database, ready. Closed on exit.

    With `setup` (development, and the explicit migration step `python -m app.db.migrate`) LangGraph creates or
    upgrades its own checkpoint tables. Without it (staging and production startup) nothing is changed: the
    tables must already be at LangGraph's latest migration, or this raises CheckpointSchemaError."""
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite":
        async with FencedSqliteSaver.from_conn_string(checkpoint_path) as saver:
            await (saver.setup() if setup else require_checkpoint_schema(saver))
            yield saver
    elif url.get_backend_name() == "postgresql":
        async with FencedPostgresSaver.from_conn_string(url.set(drivername="postgresql")
                                                        .render_as_string(hide_password=False)) as saver:
            await (saver.setup() if setup else require_checkpoint_schema(saver))
            yield saver
    else:
        raise ValueError("DATABASE_URL must use SQLite or PostgreSQL")


class CheckpointSchemaError(RuntimeError):
    pass


async def require_checkpoint_schema(saver) -> None:
    """The checkpoint tables exist, at LangGraph's latest migration (PostgreSQL keeps a version table)."""
    from app.graph.checkpoint_store import checkpoint_version
    current, expected = await checkpoint_version(saver)
    if current != expected:
        raise CheckpointSchemaError(f"The checkpoint schema is at {current}, expected {expected}. "
                                    "Run `python -m app.db.migrate` from backend/ before starting the API.")
