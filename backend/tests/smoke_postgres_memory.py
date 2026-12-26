"""Memory Lane's saved details on a real PostgreSQL: the 0008 migration over existing details (up, down and up
again, against the models), the kept limits when many writes arrive at once, two edits made from the same
version, the same detail written twice at once, an account's first change arriving from several requests, and
the fence that stops a chat turn saving what it captured once the user has changed something. Every detail is
synthetic.

Not part of the normal run. Point it at a disposable database whose name contains "test", as for
tests/smoke_postgres.py (same fixture, same rules: a schema of its own per test, never another database):

    SAATHI_TEST_POSTGRES_URL='postgresql+psycopg://user@/saathi_test?host=/path/to/socket&port=55437' \\
        python -m pytest tests/smoke_postgres_memory.py

The requests run at once on one event loop, each with its own connection, so PostgreSQL's row locks decide the
order, as they would across server workers.
"""
import asyncio
from collections import Counter
from uuid import uuid4

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import func, inspect, select, text

from app.config import settings
from app.core.errors import AppError
from app.db import memory, migrate, session
from app.db.models import Base, MemorySetting, SavedMemory, User
from app.schemas.memories import DetailCreate, DetailUpdate
from app.services import memories as service
from tests.smoke_postgres import on_postgres  # noqa: F401  (the fixture)

NEW_COLUMNS = {"version", "kept", "origin", "updated_at", "edited_at"}


async def adult() -> str:
    user_id = f"smoke-{uuid4().hex[:8]}"
    async with session.SessionLocal() as db:
        db.add(User(id=user_id, name="Asha", is_adult=True, age=30, preferred_language="english"))
        await db.commit()
    return user_id


async def outcome(call):
    try:
        return await call
    except AppError as error:
        return error.code


async def create(user_id: str, quote: str, persona: str = "aarav"):
    """The new detail's ID, or ("existing", ID) when the same text was already kept."""
    async with session.SessionLocal() as db:
        detail, created = await service.create_detail(db, user_id, DetailCreate(persona=persona, kind="preference", quote=quote))
        return detail.id if created else ("existing", detail.id)


async def kept(user_id: str) -> dict[str, int]:
    async with session.SessionLocal() as db:
        rows = await db.execute(select(SavedMemory.persona, func.count()).where(SavedMemory.user_id == user_id, SavedMemory.kept)
                                .group_by(SavedMemory.persona))
        return dict(rows.all())


async def stored(user_id: str) -> list[str]:
    async with session.SessionLocal() as db:
        return list((await db.scalars(select(SavedMemory.content).where(SavedMemory.user_id == user_id))).all())


async def generation(user_id: str) -> int:
    async with session.SessionLocal() as db:
        return (await memory.read_fence(db, user_id))[1]


def test_0008_keeps_existing_details_matches_the_models_and_downgrades(on_postgres):
    async def scenario(engine):
        async def schema():
            async with engine.connect() as connection:
                return await connection.run_sync(lambda conn: (
                    {column["name"] for column in inspect(conn).get_columns("saved_memories")},
                    set(inspect(conn).get_table_names()),
                    compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)))

        async with engine.begin() as connection:
            await connection.run_sync(lambda sync: command.upgrade(migrate.alembic_config(sync), "0007_mood_checkins"))
            await connection.execute(text(
                "INSERT INTO saved_memories (id, user_id, persona, kind, content, is_shared, created_at, expires_at) VALUES "
                "('m1', 'u1', 'friend', 'preference', 'I prefer quiet rooms', true, now() - interval '3 days', now() + interval '80 days')"))
        await migrate.migrate_database()
        columns, tables, differences = await schema()
        assert NEW_COLUMNS <= columns and "memory_settings" in tables and differences == []
        assert await migrate.current_revision() == migrate.head_revision() == "0009_auth_session_details"
        async with engine.connect() as connection:
            row = (await connection.execute(text(
                "SELECT content, is_shared, version, kept, origin, updated_at, edited_at FROM saved_memories"))).one()
            settings_rows = (await connection.execute(text("SELECT count(*) FROM memory_settings"))).scalar()
        # Nothing invented: version 1, not kept, no origin and no edit time.
        assert tuple(row) == ("I prefer quiet rooms", True, 1, False, None, None, None) and settings_rows == 0

        async with engine.begin() as connection:
            await connection.run_sync(lambda sync: command.downgrade(migrate.alembic_config(sync), "0007_mood_checkins"))
        columns, tables, _ = await schema()
        assert not NEW_COLUMNS & columns and "memory_settings" not in tables
        async with engine.connect() as connection:
            assert (await connection.execute(text("SELECT content FROM saved_memories"))).scalar() == "I prefer quiet rooms"
        await migrate.migrate_database()
        columns, tables, differences = await schema()
        assert NEW_COLUMNS <= columns and "memory_settings" in tables and differences == []

    on_postgres(scenario, migrated=False)


def test_writes_at_once_never_pass_the_kept_limits(on_postgres, monkeypatch):
    monkeypatch.setattr(settings, "memory_kept_items", 3)
    monkeypatch.setattr(settings, "memory_account_kept_items", 5)

    async def scenario(engine):
        user_id = await adult()
        results = await asyncio.gather(*(outcome(create(user_id, f"I like quiet place number {index}")) for index in range(10)))
        assert Counter(result if result == "limit_reached" else "saved" for result in results) == {"saved": 3, "limit_reached": 7}
        others = ["meera", "kabir", "ananya"] * 3
        results = await asyncio.gather(*(outcome(create(user_id, f"I enjoy long walks number {index}", persona))
                                         for index, persona in enumerate(others)))
        assert Counter(result if result == "limit_reached" else "saved" for result in results) == {"saved": 2, "limit_reached": 7}
        counts = await kept(user_id)
        assert counts["friend"] == 3 and sum(counts.values()) == 5
        # A refused write is rolled back whole, its fence step included.
        assert await generation(user_id) == 5

    on_postgres(scenario)


def test_of_two_edits_from_the_same_version_one_wins_and_the_other_is_told(on_postgres):
    async def scenario(engine):
        user_id = await adult()
        for round_ in range(5):
            detail_id = await create(user_id, f"My exam is in room {round_}")

            async def edit(quote):
                async with session.SessionLocal() as db:
                    return (await service.edit_detail(db, user_id, detail_id, DetailUpdate(persona="aarav", version=1, quote=quote))).version

            first, second = f"My exam moved to room {round_}A", f"My exam moved to room {round_}B"
            results = await asyncio.gather(outcome(edit(first)), outcome(edit(second)))
            assert sorted(results, key=str) == [2, "version_conflict"], results
            async with session.SessionLocal() as db:
                row = await db.get(SavedMemory, detail_id)
                assert row.version == 2 and row.edited_at is not None
                assert row.content == (first if results[0] == 2 else second)

    on_postgres(scenario)


def test_the_same_detail_written_at_once_is_kept_once(on_postgres):
    async def scenario(engine):
        user_id = await adult()
        results = await asyncio.gather(*(create(user_id, "I prefer tea to coffee") for _ in range(4)))
        ids = {result if isinstance(result, str) else result[1] for result in results}
        assert len(ids) == 1 and sum(isinstance(result, str) for result in results) == 1
        assert await stored(user_id) == ["I prefer tea to coffee"]

    on_postgres(scenario)


def test_an_accounts_first_changes_from_several_requests_make_one_fence(on_postgres):
    async def scenario(engine):
        user_id = await adult()
        results = await asyncio.gather(*(create(user_id, f"I like the number {index}") for index in range(4)))
        assert all(isinstance(result, str) for result in results)
        async with session.SessionLocal() as db:
            assert await db.scalar(select(func.count()).select_from(MemorySetting).where(MemorySetting.user_id == user_id)) == 1
        assert await generation(user_id) == 4

    on_postgres(scenario)


def test_a_turn_saves_nothing_it_captured_after_the_user_changed_something(on_postgres):
    async def scenario(engine):
        user_id = await adult()
        scope = service.any_scope("aarav")
        message = "I prefer quiet mornings before work"
        candidates = [{"kind": "preference", "quote": "I prefer quiet mornings"}]

        async def turn(started: int) -> int:
            async with session.SessionLocal() as db:
                saved = await memory.save_candidates(db, user_id, scope, message, candidates, started)
                await db.commit()
                return saved

        async def pause(paused: bool):
            async with session.SessionLocal() as db:
                await service.change_settings(db, user_id, paused)

        started = await generation(user_id)
        await pause(True)
        assert await turn(started) == 0
        await pause(False)
        assert await turn(started) == 0, "resuming doesn't make an older turn current"
        assert await turn(await generation(user_id)) == 1
        assert await stored(user_id) == ["I prefer quiet mornings"]

        async def forget_all():
            async with session.SessionLocal() as db:
                await service.forget_all(db, user_id)

        # At once with "forget every saved detail": saved first and then deleted, or refused. Never left behind.
        await forget_all()
        for _ in range(10):
            started = await generation(user_id)
            await asyncio.gather(turn(started), forget_all())
            assert await stored(user_id) == []

    on_postgres(scenario)
