"""The cloud mood history on a real PostgreSQL: the 0007 migration (with its partial unique index and
intensity check), limits under concurrency (one account's and the deployment's, across accounts), one row
per device check-in, one live Home check-in per day when devices save it at once, conflicting edits and
deletes, imports from two devices, and the generation fence. Every check-in is synthetic.

Not part of the normal run. Point it at a disposable database whose name contains "test", as for
tests/smoke_postgres.py (same fixture, same rules: a schema of its own per test, never another database):

    SAATHI_TEST_POSTGRES_URL='postgresql+psycopg://user@/saathi_test?host=/path/to/socket&port=55437' \\
        python -m pytest tests/smoke_postgres_mood.py

The requests run at once on one event loop, each with its own connection, so PostgreSQL's row locks and
unique indexes decide who wins, as they would across server workers.
"""
import asyncio
from collections import Counter
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.errors import AppError
from app.db import migrate, session
from app.db.models import Base, MoodCheckin, MoodSetting
from app.schemas.moods import CheckinCreate, CheckinUpdate, ImportIn, SettingsIn
from app.services import moods as service
from tests.smoke_postgres import on_postgres  # noqa: F401  (the fixture)

MOOD_TABLES = {"mood_checkins", "mood_settings"}


@pytest.fixture(autouse=True)
def cloud(monkeypatch):
    monkeypatch.setattr(settings, "mood_cloud_enabled", True)


def user() -> str:
    return f"smoke-{uuid4().hex[:8]}"


def checkin(client_id: str | None = None, note: str = "", source: str = "mood-insights", mood: str = "calm") -> CheckinCreate:
    return CheckinCreate(client_id=client_id or f"c-{uuid4().hex[:12]}", mood=mood, note=note, day="2026-12-20",
                         recorded_at="2026-12-20T03:30:00Z", time_zone="Asia/Kolkata", source=source)


async def enabled(user_id: str) -> int:
    async with session.SessionLocal() as db:
        return (await service.change_settings(db, user_id, SettingsIn(enabled=True, consent=True))).generation


async def outcome(call):
    try:
        return await call
    except AppError as error:
        return error.code


async def create(user_id: str, generation: int, item: CheckinCreate):
    async with session.SessionLocal() as db:
        _, created = await service.create(db, user_id, item, generation)
        return "saved" if created else "existing"


async def totals(user_id: str) -> tuple[int, int, int, int]:
    async with session.SessionLocal() as db:
        row = await db.get(MoodSetting, user_id)
        live = await db.scalar(select(func.count()).select_from(MoodCheckin).where(
            MoodCheckin.user_id == user_id, MoodCheckin.deleted_at.is_(None)))
        stored = await db.scalar(select(func.coalesce(func.sum(MoodCheckin.note_bytes), 0)).where(
            MoodCheckin.user_id == user_id))
        return row.checkin_count, live, row.note_bytes, stored


def test_the_mood_tables_migrate_match_the_models_enforce_their_rules_and_downgrade(on_postgres):
    async def scenario(engine):
        async def inspected():
            async with engine.connect() as connection:
                return await connection.run_sync(lambda conn: (
                    set(inspect(conn).get_table_names()),
                    compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata),
                    {index["name"]: index for index in inspect(conn).get_indexes("mood_checkins")},
                    {unique["name"] for unique in inspect(conn).get_unique_constraints("mood_checkins")},
                    {check["name"] for check in inspect(conn).get_check_constraints("mood_checkins")},
                    [key for table in MOOD_TABLES for key in inspect(conn).get_foreign_keys(table)]))

        await migrate.migrate_database()
        tables, differences, indexes, uniques, checks, foreign_keys = await inspected()
        assert MOOD_TABLES <= tables and differences == [] and foreign_keys == []
        assert uniques == {"uq_mood_checkins_client"} and checks == {"ck_mood_checkins_intensity"}
        # PostgreSQL lists a unique constraint's index too.
        assert set(indexes) - uniques == {"ix_mood_checkins_user_listing", "ix_mood_checkins_deleted_at", "uq_mood_checkins_home_day"}
        home_day = indexes["uq_mood_checkins_home_day"]
        assert home_day["unique"] and "deleted_at IS NULL" in home_day["dialect_options"]["postgresql_where"]
        assert await migrate.current_revision() == migrate.head_revision() == "0009_auth_session_details"

        insert = ("INSERT INTO mood_checkins (id, user_id, client_id, mood, intensity, note, note_bytes, local_date, source, "
                  "version, created_at, updated_at) VALUES (:id, 'u1', :id, 'good', :intensity, '', 0, '2026-12-20', :source, "
                  "1, now(), now())")
        async with engine.begin() as connection:
            await connection.execute(text(insert), {"id": "h1", "intensity": None, "source": "home"})
            await connection.execute(text(insert), {"id": "d1", "intensity": 5, "source": "mood-insights"})
            await connection.execute(text(insert), {"id": "d2", "intensity": 1, "source": "mood-insights"})
        for values in ({"id": "h2", "intensity": None, "source": "legacy-home"}, {"id": "bad", "intensity": 6, "source": "mood-insights"}):
            with pytest.raises(IntegrityError):
                async with engine.begin() as connection:
                    await connection.execute(text(insert), values)
        async with engine.begin() as connection:
            await connection.execute(text("UPDATE mood_checkins SET deleted_at = now() WHERE id = 'h1'"))
            await connection.execute(text(insert), {"id": "h3", "intensity": None, "source": "home"})

        async with engine.begin() as connection:
            await connection.run_sync(lambda sync: command.downgrade(migrate.alembic_config(sync), "0006_diary_entries"))
        async with engine.connect() as connection:
            after = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
        assert not MOOD_TABLES & after and {"diary_entries", "relax_sessions", "chat_groups"} <= after
        await migrate.migrate_database()
        assert await migrate.current_revision() == "0009_auth_session_details"
        tables, differences, *_ = await inspected()
        assert differences == [] and MOOD_TABLES <= tables

    on_postgres(scenario, migrated=False)


def test_upgrading_from_0006_keeps_diary_rows(on_postgres):
    async def scenario(engine):
        async with engine.begin() as connection:
            await connection.run_sync(lambda sync: command.upgrade(migrate.alembic_config(sync), "0006_diary_entries"))
            await connection.execute(text(
                "INSERT INTO diary_entries (id, user_id, client_id, body, journal_date, content_bytes, version, created_at, "
                "updated_at) VALUES ('e1', 'u1', 'c1', 'Synthetic writing', '2026-12-20', 17, 1, now(), now())"))
        await migrate.migrate_database()
        async with engine.connect() as connection:
            assert (await connection.execute(text("SELECT body FROM diary_entries"))).scalar() == "Synthetic writing"
            assert (await connection.execute(text("SELECT count(*) FROM mood_checkins"))).scalar() == 0

    on_postgres(scenario, migrated=False)


def test_simultaneous_saves_cannot_pass_the_check_in_limit(on_postgres, monkeypatch):
    monkeypatch.setattr(settings, "mood_max_checkins", 5)          # under the setting's floor, for a short test

    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)
        results = await asyncio.gather(*(outcome(create(user_id, generation, checkin())) for _ in range(12)))
        assert Counter(results) == {"saved": 5, "mood_limit": 7}
        count, live, used, stored = await totals(user_id)
        assert count == live == 5 and used == stored

    on_postgres(scenario)


def test_simultaneous_saves_cannot_pass_the_note_limit(on_postgres, monkeypatch):
    monkeypatch.setattr(settings, "mood_max_note_bytes", 1_000)

    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)
        results = await asyncio.gather(*(outcome(create(user_id, generation, checkin(note="é" * 150)))   # 300 bytes each
                                         for _ in range(8)))
        assert Counter(results) == {"saved": 3, "mood_limit": 5}
        count, live, used, stored = await totals(user_id)
        assert count == live == 3 and used == stored == 900

    on_postgres(scenario)


def test_devices_saving_the_days_home_check_in_at_once_keep_one(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)
        results = await asyncio.gather(*(outcome(create(user_id, generation, checkin(f"device-{index}", source="home", mood="good")))
                                         for index in range(8)))
        assert Counter(results) == {"saved": 1, "mood_home_exists": 7}
        count, live, used, stored = await totals(user_id)
        assert count == live == 1 and used == stored
        async with session.SessionLocal() as db:
            assert await db.scalar(select(func.count()).select_from(MoodCheckin).where(MoodCheckin.source == "home")) == 1

    on_postgres(scenario)


def test_simultaneous_creates_of_one_device_check_in_make_one_row(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)
        results = await asyncio.gather(*(outcome(create(user_id, generation, checkin("same-checkin"))) for _ in range(6)))
        assert Counter(results) == {"saved": 1, "existing": 5}
        count, live, used, stored = await totals(user_id)
        assert count == live == 1 and used == stored

    on_postgres(scenario)


def test_simultaneous_edits_from_one_version_let_exactly_one_through(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)
        async with session.SessionLocal() as db:
            saved, _ = await service.create(db, user_id, checkin(note="Start"), generation)

        async def edit(index):
            async with session.SessionLocal() as db:
                return (await service.update_checkin(db, user_id, saved.id, CheckinUpdate(
                    version=1, generation=generation, note="x" * (index + 1)))).version

        results = await asyncio.gather(*(outcome(edit(index)) for index in range(6)))
        assert Counter(results) == {2: 1, "mood_conflict": 5}
        count, live, used, stored = await totals(user_id)
        assert used == stored

    on_postgres(scenario)


def test_a_delete_racing_edits_leaves_consistent_totals(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)
        async with session.SessionLocal() as db:
            saved, _ = await service.create(db, user_id, checkin(note="Start"), generation)

        async def delete():
            async with session.SessionLocal() as db:
                await service.remove(db, user_id, saved.id, 1, generation)
                return "deleted"

        async def edit():
            async with session.SessionLocal() as db:
                await service.update_checkin(db, user_id, saved.id, CheckinUpdate(version=1, generation=generation, note="Edited"))
                return "edited"

        results = await asyncio.gather(outcome(delete()), outcome(edit()), outcome(edit()))
        assert results.count("deleted") + results.count("edited") == 1
        count, live, used, stored = await totals(user_id)
        assert count == live and used == stored

    on_postgres(scenario)


def test_turning_the_history_off_fences_writes_already_on_their_way(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)

        async def off():
            async with session.SessionLocal() as db:
                await service.change_settings(db, user_id, SettingsIn(enabled=False))
                return "off"

        writes = [outcome(create(user_id, generation, checkin())) for _ in range(10)]
        results = await asyncio.gather(*writes[:5], outcome(off()), *writes[5:])
        assert "off" in results and set(results) <= {"saved", "off", "mood_sync_changed"}
        count, live, used, stored = await totals(user_id)
        assert count == live == results.count("saved") and used == stored
        assert await outcome(create(user_id, generation, checkin())) == "mood_sync_changed"
        async with session.SessionLocal() as db:
            assert (await db.get(MoodSetting, user_id)).generation == generation + 1

    on_postgres(scenario)


def test_deleting_everything_while_saves_run_leaves_nothing_half_counted(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)

        async def clear():
            async with session.SessionLocal() as db:
                return (await service.remove_all(db, user_id, generation)).generation

        results = await asyncio.gather(*(outcome(create(user_id, generation, checkin())) for _ in range(6)),
                                       outcome(clear()), *(outcome(create(user_id, generation, checkin())) for _ in range(6)))
        assert generation + 1 in results
        count, live, used, stored = await totals(user_id)
        assert count == live == 0 and used == stored

    on_postgres(scenario)


def test_accounts_saving_at_once_cannot_pass_the_deployment_limits(on_postgres, monkeypatch):
    monkeypatch.setattr(settings, "mood_total_bytes", 200)            # five notes of 40 bytes, from anyone

    async def scenario(engine):
        accounts = [user() for _ in range(6)]
        generations = [await enabled(user_id) for user_id in accounts]
        results = await asyncio.gather(*(outcome(create(user_id, generation, checkin(note="x" * 40)))
                                         for user_id, generation in zip(accounts * 3, generations * 3)))
        assert Counter(results) == {"saved": 5, "mood_storage_full": 13}
        async with session.SessionLocal() as db:
            assert await db.scalar(select(func.sum(MoodSetting.note_bytes))) == 200
            assert await db.scalar(select(func.sum(MoodCheckin.note_bytes))) == 200
        monkeypatch.setattr(settings, "mood_total_checkins", 8)        # three more check-ins, from anyone
        results = await asyncio.gather(*(outcome(create(user_id, generation, checkin()))
                                         for user_id, generation in zip(accounts * 2, generations * 2)))
        assert Counter(results) == {"saved": 3, "mood_storage_full": 9}
        async with session.SessionLocal() as db:
            assert await db.scalar(select(func.sum(MoodSetting.checkin_count))) == 8
        for user_id in accounts:
            count, live, used, stored = await totals(user_id)
            assert count == live and used == stored

    on_postgres(scenario)


def test_accounts_turning_it_on_at_once_cannot_pass_the_admission_limit(on_postgres, monkeypatch):
    monkeypatch.setattr(settings, "mood_max_accounts", 4)

    async def scenario(engine):
        async def turn_on(user_id):
            async with session.SessionLocal() as db:
                return (await service.change_settings(db, user_id, SettingsIn(enabled=True, consent=True))).enabled

        results = await asyncio.gather(*(outcome(turn_on(user())) for _ in range(10)))
        assert Counter(results) == {True: 4, "mood_cloud_full": 6}

    on_postgres(scenario)


async def run_import(user_id: str, generation: int, batch: list[CheckinCreate]):
    async with session.SessionLocal() as db:
        return await service.import_checkins(db, user_id, ImportIn(
            generation=generation, checkins=[item.model_dump(mode="json", exclude_none=True) for item in batch]))


def test_an_import_racing_the_off_switch_saves_nothing_after_it(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)

        async def off():
            async with session.SessionLocal() as db:
                return (await service.change_settings(db, user_id, SettingsIn(enabled=False))).generation

        batches = [[checkin() for _ in range(5)] for _ in range(4)]
        results = await asyncio.gather(*(outcome(run_import(user_id, generation, batch)) for batch in batches[:2]),
                                       outcome(off()),
                                       *(outcome(run_import(user_id, generation, batch)) for batch in batches[2:]))
        assert generation + 1 in results
        statuses = Counter(item.status for report in results if hasattr(report, "results") for item in report.results)
        assert set(statuses) <= {"imported", "failed"}
        count, live, used, stored = await totals(user_id)
        assert count == live == statuses["imported"] and used == stored
        assert await outcome(run_import(user_id, generation, [checkin()])) == "mood_sync_changed"

    on_postgres(scenario)


def test_two_devices_importing_the_same_check_ins_save_each_once(on_postgres):
    async def scenario(engine):
        user_id = user()
        generation = await enabled(user_id)
        batch = [checkin(f"shared-{index}", note=f"Synthetic shared note {index}.") for index in range(6)]
        batch.append(checkin("shared-home", source="home", mood="great"))
        reports = await asyncio.gather(*(run_import(user_id, generation, batch) for _ in range(2)))
        for index in range(len(batch)):
            seen = sorted(report.results[index].status for report in reports)
            assert seen == ["imported", "skipped"], seen
        count, live, used, stored = await totals(user_id)
        assert count == live == 7 and used == stored

    on_postgres(scenario)
