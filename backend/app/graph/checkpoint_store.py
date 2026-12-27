"""Read and count rows in LangGraph's checkpoint store, through the saver's own connection.

The SQLite saver (development) keeps `checkpoints` and pending `writes` in its own file; the PostgreSQL saver
keeps `checkpoints`, `checkpoint_blobs` and `checkpoint_writes` in the application database. Deleting goes
through the saver's supported `adelete_thread`, which removes every namespace and pending write of a thread.
Everything here only reads, so it needs no fence. Prefixes are matched exactly with `substr`/`left`, never
with LIKE, so an account ID can't match a longer one that starts the same way (the caller ends prefixes
with ":").
"""
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

SQLITE_TABLES = ("checkpoints", "writes")
POSTGRES_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")


def is_sqlite(saver) -> bool:
    return isinstance(saver, AsyncSqliteSaver)


def tables(saver) -> tuple[str, ...]:
    return SQLITE_TABLES if is_sqlite(saver) else POSTGRES_TABLES


async def _rows(saver, sql: str, params: tuple) -> list[tuple]:
    if is_sqlite(saver):
        async with saver.lock, saver.conn.execute(sql, params) as cursor:
            return [tuple(row) for row in await cursor.fetchall()]
    async with saver._cursor() as cursor:            # the saver's connection, locks and schema
        await cursor.execute(sql.replace("?", "%s"), params)
        return [tuple(row.values()) if isinstance(row, dict) else tuple(row) for row in await cursor.fetchall()]


def _prefix_test(saver) -> str:
    return "substr(thread_id, 1, ?) = ?" if is_sqlite(saver) else "left(thread_id, ?) = ?"


async def thread_ids(saver, prefix: str, after: str = "", limit: int = 500, *, checkpoints_only: bool = False) -> list[str]:
    """Distinct thread IDs that start with `prefix`, after `after`, in order. With `checkpoints_only`, only
    threads with a checkpoint; otherwise pending writes (and PostgreSQL's blobs) count too."""
    sources = ("checkpoints",) if checkpoints_only else tables(saver)
    union = " UNION ".join(f"SELECT thread_id FROM {table}" for table in sources)
    sql = (f"SELECT DISTINCT thread_id FROM ({union}) AS threads WHERE {_prefix_test(saver)} AND thread_id > ? "
           "ORDER BY thread_id LIMIT ?")
    return [row[0] for row in await _rows(saver, sql, (len(prefix), prefix, after, limit))]


async def count_threads(saver, ids: list[str]) -> int:
    """Rows left for exactly these thread IDs, across every checkpoint table."""
    if not ids:
        return 0
    marks = ", ".join("?" for _ in ids)
    total = 0
    for table in tables(saver):
        total += (await _rows(saver, f"SELECT count(*) FROM {table} WHERE thread_id IN ({marks})", tuple(ids)))[0][0]
    return total


async def count_prefix(saver, prefix: str) -> int:
    """Rows left for every thread ID that starts with `prefix`, across every checkpoint table."""
    total = 0
    for table in tables(saver):
        total += (await _rows(saver, f"SELECT count(*) FROM {table} WHERE {_prefix_test(saver)}",
                              (len(prefix), prefix)))[0][0]
    return total


async def checkpoint_version(saver) -> tuple[int | None, int]:
    """(the checkpoint schema's version, the version this LangGraph expects). SQLite has no version table: its
    tables being there counts as the latest. A missing table or version reads as None."""
    if is_sqlite(saver):
        found = {row[0] for row in await _rows(saver, "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN (?, ?)",
                                               SQLITE_TABLES)}
        return (0 if found == set(SQLITE_TABLES) else None), 0
    expected = len(saver.MIGRATIONS) - 1
    try:
        rows = await _rows(saver, "SELECT max(v) FROM checkpoint_migrations", ())
    except Exception:           # the table isn't there: never provisioned
        return None, expected
    return (rows[0][0] if rows else None), expected


async def ping(saver) -> None:
    """One trivial read through the saver's own connection (readiness)."""
    await _rows(saver, "SELECT 1", ())
