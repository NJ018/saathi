"""Measure how much database space the cloud mood history takes, using synthetic check-ins only.

    python scripts/measure_mood_storage.py                       # SQLite, in a temporary directory
    python scripts/measure_mood_storage.py --postgres URL        # also PostgreSQL; the database name must contain "test"

For each kind of check-in it stores `--checkins` rows in fresh tables (a temporary SQLite file, or a new
schema that is dropped afterwards on PostgreSQL) and reports the space used per check-in, indexes included,
next to the note bytes the account limit counts. Notes are seeded pseudo-random words in English, Hinglish
and Hindi, or emoji, so PostgreSQL's compression of long values is close to what real notes get. Deletion
markers are measured too. Nothing outside the temporary file or schema is touched.
"""
import argparse
import asyncio
import random
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import insert, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db.models import MoodCheckin, MoodSetting  # noqa: E402

ENGLISH = ("today", "felt", "quiet", "morning", "walk", "rain", "friend", "work", "tired", "hopeful", "after", "lunch")
HINGLISH = ("aaj", "mann", "shaant", "tha", "thoda", "accha", "laga", "kaam", "zyada", "thak", "gaya", "chai")
HINDI = ("आज", "मन", "शांत", "था", "थोड़ा", "अच्छा", "लगा", "बारिश", "दोस्त", "काम", "थकान", "चाय")
EMOJI = ("😊", "😔", "🌧", "☕", "💛", "🙂", "😤", "🌙", "✨", "🌿")
MOODS = ("low", "tense", "okay", "good", "great", "happy", "calm", "sad", "anxious", "frustrated")
# (label, word list, characters); characters 0 is a check-in without a note, None a deletion marker.
KINDS = (("no note", (), 0), ("English, 100", ENGLISH, 100), ("English, 600", ENGLISH, 600),
         ("Hinglish, 600", HINGLISH, 600), ("Hindi, 600", HINDI, 600), ("emoji, 600", EMOJI, 600),
         ("marker", (), None))


def note(rng: random.Random, words: tuple, characters: int) -> str:
    if not characters:
        return ""
    if words is EMOJI:
        return "".join(rng.choice(EMOJI) for _ in range(characters))
    chosen, length = [], 0
    while length < characters:
        word = rng.choice(words)
        chosen.append(word)
        length += len(word) + 1
    return " ".join(chosen)[:characters]


def rows(user_id: str, words: tuple, characters: int | None, count: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    now = datetime.now(timezone.utc)
    result = []
    for index in range(count):
        made = datetime(2026, 1, 1, 3, 30, tzinfo=timezone.utc) + timedelta(hours=7 * index)
        if characters is None:
            result.append({"id": str(uuid4()), "user_id": user_id, "client_id": str(uuid4()), "mood": None, "intensity": None,
                           "note": None, "note_bytes": 0, "recorded_at": None, "local_date": None, "time_zone": None,
                           "source": None, "version": 2, "created_at": now, "updated_at": now, "deleted_at": now})
            continue
        text_ = note(rng, words, characters)
        result.append({"id": str(uuid4()), "user_id": user_id, "client_id": str(uuid4()), "mood": MOODS[index % 10],
                       "intensity": (index % 5) + 1 if index % 3 else None, "note": text_, "note_bytes": len(text_.encode()),
                       "recorded_at": made, "local_date": date.fromordinal(made.date().toordinal()), "time_zone": "Asia/Kolkata",
                       "source": "home" if index % 4 == 0 else "mood-insights", "version": 1, "created_at": now,
                       "updated_at": now, "deleted_at": None})
    return result


async def create_tables(engine) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(lambda sync: MoodCheckin.__table__.create(sync))
        await connection.run_sync(lambda sync: MoodSetting.__table__.create(sync))


async def measure_sqlite(words: tuple, characters: int | None, count: int) -> tuple[int, int]:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "moods.db"
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        await create_tables(engine)
        async with engine.begin() as connection:
            await connection.execute(text("VACUUM"))
        empty = path.stat().st_size
        data = rows("measure", words, characters, count, characters or 7)
        async with engine.begin() as connection:
            await connection.execute(insert(MoodCheckin), data)
        async with engine.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            await connection.execute(text("VACUUM"))
        await engine.dispose()
        return path.stat().st_size - empty, sum(row["note_bytes"] for row in data)


async def measure_postgres(url: str, words: tuple, characters: int | None, count: int) -> tuple[int, int]:
    schema = f"measure_{uuid4().hex[:12]}"
    admin = create_async_engine(url)
    async with admin.begin() as connection:
        await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_async_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        await create_tables(engine)
        async with engine.connect() as connection:
            empty = await connection.scalar(text("SELECT pg_total_relation_size('mood_checkins')"))
        data = rows("measure", words, characters, count, characters or 7)
        async with engine.begin() as connection:
            await connection.execute(insert(MoodCheckin), data)
        async with engine.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            await connection.execute(text("VACUUM ANALYZE mood_checkins"))
            used = await connection.scalar(text("SELECT pg_total_relation_size('mood_checkins')"))
        return used - empty, sum(row["note_bytes"] for row in data)
    finally:
        await engine.dispose()
        async with admin.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--checkins", type=int, default=2_000)
    parser.add_argument("--postgres", default="")
    options = parser.parse_args()
    if options.postgres and "test" not in (make_url(options.postgres).database or ""):
        raise SystemExit("Refusing to run: the PostgreSQL database name must contain 'test'.")
    print(f"{options.checkins} synthetic check-ins per kind; bytes are per check-in, indexes included")
    print(f"{'database':<10} {'kind':<15} {'note bytes':>10} {'stored':>8} {'beyond note':>12}")
    for label, words, characters in KINDS:
        targets = [("sqlite", measure_sqlite(words, characters, options.checkins))]
        if options.postgres:
            targets.append(("postgres", measure_postgres(options.postgres, words, characters, options.checkins)))
        for name, task in targets:
            used, counted = await task
            per_used, per_counted = used / options.checkins, counted / options.checkins
            print(f"{name:<10} {label:<15} {per_counted:>10,.0f} {per_used:>8,.0f} {per_used - per_counted:>12,.0f}")


if __name__ == "__main__":
    asyncio.run(main())
