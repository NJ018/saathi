"""Measure how much database space My Diary's cloud entries take, using synthetic entries only.

    python scripts/measure_diary_storage.py                       # SQLite, in a temporary directory
    python scripts/measure_diary_storage.py --postgres URL        # also PostgreSQL; the database name must contain "test"

For each body size it stores `--entries` entries in fresh tables (a temporary SQLite file, or a new schema
that is dropped afterwards on PostgreSQL) and reports the space used per entry beyond the counted UTF-8
bytes. The text is seeded pseudo-random words in English, Hinglish and Hindi, so PostgreSQL's compression
of long values is close to what real writing gets. Nothing outside the temporary file or schema is touched.
"""
import argparse
import asyncio
import random
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import insert, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db.models import DiaryEntry, DiarySetting  # noqa: E402

WORDS = ("today", "felt", "quiet", "morning", "chai", "walk", "rain", "friend", "work", "tired", "hopeful", "aaj", "mann",
         "shaant", "tha", "thoda", "accha", "laga", "आज", "मन", "शांत", "था", "थोड़ा", "अच्छा", "लगा", "बारिश", "दोस्त")
SIZES = (200, 2_000, 10_000, 50_000)


def writing(rng: random.Random, characters: int) -> str:
    words, length = [], 0
    while length < characters:
        word = rng.choice(WORDS)
        words.append(word)
        length += len(word) + 1
    return " ".join(words)[:characters]


def rows(user_id: str, characters: int, count: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    now = datetime.now(timezone.utc)
    result = []
    for index in range(count):
        body, title, tags = writing(rng, characters), writing(rng, 30), ["gratitude", "work"][: index % 3]
        result.append({"id": str(uuid4()), "user_id": user_id, "client_id": str(uuid4()), "title": title, "body": body,
                       "journal_date": date(2026, 1 + index % 12, 1 + index % 28), "mood": "calm", "tags": tags,
                       "content_bytes": len(title.encode()) + len(body.encode()) + sum(len(t.encode()) for t in tags),
                       "version": 1, "created_at": now, "updated_at": now})
    return result


async def create_tables(engine) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(lambda sync: DiaryEntry.__table__.create(sync))
        await connection.run_sync(lambda sync: DiarySetting.__table__.create(sync))


async def measure_sqlite(characters: int, count: int) -> tuple[int, int]:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "diary.db"
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        await create_tables(engine)
        async with engine.begin() as connection:
            await connection.execute(text("VACUUM"))
        empty = path.stat().st_size
        data = rows("measure", characters, count, characters)
        async with engine.begin() as connection:
            await connection.execute(insert(DiaryEntry), data)
        async with engine.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            await connection.execute(text("VACUUM"))
        await engine.dispose()
        return path.stat().st_size - empty, sum(row["content_bytes"] for row in data)


async def measure_postgres(url: str, characters: int, count: int) -> tuple[int, int]:
    schema = f"measure_{uuid4().hex[:12]}"
    admin = create_async_engine(url)
    async with admin.begin() as connection:
        await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_async_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        await create_tables(engine)
        data = rows("measure", characters, count, characters)
        async with engine.begin() as connection:
            await connection.execute(insert(DiaryEntry), data)
        async with engine.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            await connection.execute(text("VACUUM ANALYZE diary_entries"))
            used = await connection.scalar(text("SELECT pg_total_relation_size('diary_entries')"))
        return used, sum(row["content_bytes"] for row in data)
    finally:
        await engine.dispose()
        async with admin.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--entries", type=int, default=200)
    parser.add_argument("--postgres", default="")
    options = parser.parse_args()
    if options.postgres and "test" not in (make_url(options.postgres).database or ""):
        raise SystemExit("Refusing to run: the PostgreSQL database name must contain 'test'.")
    print(f"{options.entries} synthetic entries per size; bytes are per entry")
    print(f"{'database':<10} {'body chars':>10} {'counted':>9} {'stored':>9} {'ratio':>6}")
    for characters in SIZES:
        targets = [("sqlite", measure_sqlite(characters, options.entries))]
        if options.postgres:
            targets.append(("postgres", measure_postgres(options.postgres, characters, options.entries)))
        for name, task in targets:
            used, counted = await task
            per_used, per_counted = used / options.entries, counted / options.entries
            print(f"{name:<10} {characters:>10,} {per_counted:>9,.0f} {per_used:>9,.0f} {per_used / per_counted:>6.2f}")


if __name__ == "__main__":
    asyncio.run(main())
