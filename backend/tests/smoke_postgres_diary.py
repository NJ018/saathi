"""My Diary's cloud journal on a real PostgreSQL: the 0006 migration, limits under concurrency (one account's
and the deployment's, across accounts), one row per device entry, conflicting edits and deletes, imports
from two devices, and the generation fence. Every entry is synthetic.

Not part of the normal run. Point it at a disposable database whose name contains "test", as for
tests/smoke_postgres.py (same fixture, same rules: a schema of its own per test, never another database):

    SAATHI_TEST_POSTGRES_URL='postgresql+psycopg://user@/saathi_test?host=/path/to/socket&port=55437' \\
        python -m pytest tests/smoke_postgres_diary.py

The requests run at once on one event loop, each with its own connection, so PostgreSQL's row locks
decide who wins, as they would across server workers.
"""
import asyncio
from collections import Counter
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import func, inspect, select

from app.config import settings
from app.core.errors import AppError
from app.db import migrate, session
from app.db.models import Base, DiaryEntry, DiarySetting
from app.schemas.diary import EntryCreate, EntryUpdate, ImportIn, SettingsIn
from app.services import diary as service
from tests.smoke_postgres import on_postgres  # noqa: F401  (the fixture)

DIARY_TABLES = {"diary_entries", "diary_settings"}


@pytest.fixture(autouse=True)
def cloud(monkeypatch):
    monkeypatch.setattr(settings, "diary_cloud_enabled", True)


def user() -> str:
    return f"smoke-{uuid4().hex[:8]}"


def entry(client_id: str | None = None, body: str = "Synthetic writing.") -> EntryCreate:
    return EntryCreate(client_id=client_id or f"c-{uuid4().hex[:12]}", body=body, day="2026-12-20")


async def enabled(user_id: str) -> int:
    async with session.SessionLocal() as db:
        return (await service.change_settings(db, user_id, SettingsIn(enabled=True, consent=True))).generation


async def outcome(call):
    try:
        return await call
    except AppError as error:
        return error.code


async def create(user_id: str, generation: int, item: EntryCreate):
    async with session.SessionLocal() as db:
        saved, created = await service.create(db, user_id, item, generation)
        return "saved" if created else "existing"


async def totals(user_id: str) -> tuple[int, int, int, int]:
    async with session.SessionLocal() as db:
        row = await db.get(DiarySetting, user_id)
        live = await db.scalar(select(func.count()).select_from(DiaryEntry).where(
            DiaryEntry.user_id == user_id, DiaryEntry.deleted_at.is_(None)))
        stored = await db.scalar(select(func.coalesce(func.sum(DiaryEntry.content_bytes), 0)).where(
            DiaryEntry.user_id == user_id))
        return row.entry_count, live, row.content_bytes, stored


def test_the_diary_tables_migrate_match_the_models_and_downgrade(on_postgres):
    async def scenario(engine):
        async def inspected():
            async with engine.connect() as connection:
                return await connection.run_sync(lambda conn: (
                    set(inspect(conn).get_table_names()),
                    compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata),
                    {index["name"] for index in inspect(conn).get_indexes("diary_entries")},
                    {unique["name"] for unique in inspect(conn).get_unique_constraints("diary_entries")}))

        await migrate.migrate_database()
        tables, differences, indexes, uniques = await inspected()
        assert DIARY_TABLES <= tables and differences == []
        assert uniques == {"uq_diary_entries_client"}
        assert indexes - uniques == {"ix_diary_entries_user_listing", "ix_diary_entries_deleted_at"}   # PostgreSQL lists a unique constraint's index too
        assert await migrate.current_revision() == migrate.head_revision() == "0009_auth_session_details"
        async with engine.begin() as connection:
            await connection.run_sync(lambda sync: command.downgrade(migrate.alembic_config(sync), "0005_relax_sessions"))
        async with engine.connect() as connection:
            after = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
        assert not DIARY_TABLES & after and {"relax_sessions", "chat_groups"} <= after
        await migrate.migrate_database()
        assert await migrate.current_revision() == "0009_auth_session_details"

    on_postgres(scenario, migrated=False)


def test_simultaneous_saves_cannot_pass_the_entry_limit(on_postgres, monkeypatch):
    monkeypatch.setattr(settings, "diary_max_entries", 5)

    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)
        results = await asyncio.gather(*(outcome(create(user_id, generation, entry())) for _ in range(12)))
        assert Counter(results) == {"saved": 5, "diary_quota_entries": 7}
        count, live, used, stored = await totals(user_id)
        assert count == live == 5 and used == stored

    on_postgres(scenario)


def test_simultaneous_saves_cannot_pass_the_byte_limit(on_postgres, monkeypatch):
    monkeypatch.setattr(settings, "diary_max_bytes", 1_000)

    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)
        results = await asyncio.gather(*(outcome(create(user_id, generation, entry(body="é" * 150)))   # 300 bytes each
                                         for _ in range(8)))
        assert Counter(results) == {"saved": 3, "diary_quota_bytes": 5}
        count, live, used, stored = await totals(user_id)
        assert count == live == 3 and used == stored == 900

    on_postgres(scenario)


def test_simultaneous_creates_of_one_device_entry_make_one_row(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)
        results = await asyncio.gather(*(outcome(create(user_id, generation, entry("same-entry"))) for _ in range(6)))
        assert Counter(results) == {"saved": 1, "existing": 5}
        count, live, used, stored = await totals(user_id)
        assert count == live == 1 and used == stored

    on_postgres(scenario)


def test_simultaneous_edits_from_one_version_let_exactly_one_through(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)
        async with session.SessionLocal() as db:
            saved, _ = await service.create(db, user_id, entry(body="Start"), generation)

        async def edit(index):
            async with session.SessionLocal() as db:
                return (await service.update_entry(db, user_id, saved.id, EntryUpdate(
                    version=1, generation=generation, body="x" * (index + 1)))).version

        results = await asyncio.gather(*(outcome(edit(index)) for index in range(6)))
        assert Counter(results) == {2: 1, "diary_conflict": 5}
        count, live, used, stored = await totals(user_id)
        assert used == stored

    on_postgres(scenario)


def test_a_delete_racing_edits_leaves_consistent_totals(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)
        async with session.SessionLocal() as db:
            saved, _ = await service.create(db, user_id, entry(body="Start"), generation)

        async def delete():
            async with session.SessionLocal() as db:
                await service.remove(db, user_id, saved.id, 1, generation)
                return "deleted"

        async def edit():
            async with session.SessionLocal() as db:
                await service.update_entry(db, user_id, saved.id, EntryUpdate(version=1, generation=generation, body="Edited"))
                return "edited"

        results = await asyncio.gather(outcome(delete()), outcome(edit()), outcome(edit()))
        assert results.count("deleted") + results.count("edited") == 1
        count, live, used, stored = await totals(user_id)
        assert count == live and used == stored

    on_postgres(scenario)


def test_turning_the_journal_off_fences_writes_already_on_their_way(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)

        async def off():
            async with session.SessionLocal() as db:
                await service.change_settings(db, user_id, SettingsIn(enabled=False))
                return "off"

        writes = [outcome(create(user_id, generation, entry())) for _ in range(10)]
        results = await asyncio.gather(*writes[:5], outcome(off()), *writes[5:])
        assert "off" in results
        assert set(results) <= {"saved", "off", "diary_sync_changed"}
        count, live, used, stored = await totals(user_id)
        assert count == live == results.count("saved") and used == stored
        later = await outcome(create(user_id, generation, entry()))
        assert later == "diary_sync_changed"
        async with session.SessionLocal() as db:
            assert (await db.get(DiarySetting, user_id)).generation == generation + 1

    on_postgres(scenario)


def test_deleting_everything_while_saves_run_leaves_nothing_half_counted(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)

        async def clear():
            async with session.SessionLocal() as db:
                return (await service.remove_all(db, user_id, generation)).generation

        results = await asyncio.gather(*(outcome(create(user_id, generation, entry())) for _ in range(6)),
                                       outcome(clear()), *(outcome(create(user_id, generation, entry())) for _ in range(6)))
        assert generation + 1 in results
        count, live, used, stored = await totals(user_id)
        assert count == live and used == stored
        assert live == 0, "saves after the clear carry the old generation; saves before it were deleted with it"

    on_postgres(scenario)


def test_accounts_saving_at_once_cannot_pass_the_deployment_budget(on_postgres, monkeypatch):
    monkeypatch.setattr(settings, "diary_total_bytes", 200)            # five entries of 40 bytes, from anyone

    async def scenario(engine):
        accounts = [user() for _ in range(6)]
        generations = [await enabled(user_id) for user_id in accounts]
        results = await asyncio.gather(*(outcome(create(user_id, generation, entry(body="x" * 40)))
                                         for user_id, generation in zip(accounts * 3, generations * 3)))
        assert Counter(results) == {"saved": 5, "diary_storage_full": 13}
        async with session.SessionLocal() as db:
            assert await db.scalar(select(func.sum(DiarySetting.content_bytes))) == 200
            assert await db.scalar(select(func.sum(DiaryEntry.content_bytes))) == 200
        for user_id in accounts:
            count, live, used, stored = await totals(user_id)
            assert count == live and used == stored

    on_postgres(scenario)


def test_accounts_turning_it_on_at_once_cannot_pass_the_admission_limit(on_postgres, monkeypatch):
    monkeypatch.setattr(settings, "diary_max_accounts", 4)

    async def scenario(engine):
        async def turn_on(user_id):
            async with session.SessionLocal() as db:
                return (await service.change_settings(db, user_id, SettingsIn(enabled=True, consent=True))).enabled

        results = await asyncio.gather(*(outcome(turn_on(user())) for _ in range(10)))
        assert Counter(results) == {True: 4, "diary_cloud_full": 6}
        async with session.SessionLocal() as db:
            assert await db.scalar(select(func.count()).select_from(DiarySetting)
                                   .where(DiarySetting.sync_enabled.is_(True))) == 4

    on_postgres(scenario)


async def run_import(user_id: str, generation: int, batch: list[EntryCreate]):
    async with session.SessionLocal() as db:
        return await service.import_entries(db, user_id, ImportIn(
            generation=generation, entries=[item.model_dump(mode="json", exclude_none=True) for item in batch]))


def test_an_import_racing_the_off_switch_saves_nothing_after_it(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)

        async def off():
            async with session.SessionLocal() as db:
                return (await service.change_settings(db, user_id, SettingsIn(enabled=False))).generation

        batches = [[entry() for _ in range(5)] for _ in range(4)]
        results = await asyncio.gather(*(outcome(run_import(user_id, generation, batch)) for batch in batches[:2]),
                                       outcome(off()),
                                       *(outcome(run_import(user_id, generation, batch)) for batch in batches[2:]))
        assert generation + 1 in results
        statuses = Counter(item.status for report in results if hasattr(report, "results") for item in report.results)
        assert set(statuses) <= {"imported", "failed"}
        count, live, used, stored = await totals(user_id)
        assert count == live == statuses["imported"] and used == stored
        refused = await outcome(run_import(user_id, generation, [entry()]))
        assert refused == "diary_sync_changed"
        assert (await totals(user_id))[1] == live, "nothing is saved once the journal is off"

    on_postgres(scenario)


def test_two_devices_importing_the_same_entries_save_each_once(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)
        batch = [entry(f"shared-{index}", body=f"Synthetic shared entry {index}.") for index in range(6)]
        reports = await asyncio.gather(*(run_import(user_id, generation, batch) for _ in range(2)))
        for index in range(6):
            seen = sorted(report.results[index].status for report in reports)
            assert seen == ["imported", "skipped"], seen
        count, live, used, stored = await totals(user_id)
        assert count == live == 6 and used == stored

    on_postgres(scenario)
