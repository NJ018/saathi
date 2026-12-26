"""Migration 0007: the cloud mood history's two tables, an upgrade that keeps every existing row and copies
nothing in, database-level rules (one device ID per account, one live Home check-in per day, intensity 1 to
5), and a downgrade that removes only cloud mood data. Every database here is a throwaway file and every
check-in is synthetic."""
import asyncio
import sqlite3

import pytest
from sqlalchemy import inspect

from app.db import migrate, session
from tests.test_diary_storage import DIARY_TABLES, diary_entry, diary_settings
from tests.test_group_chats_storage import EXISTING_DATA, GROUP_DATA, GROUP_TABLES, alembic, execute, scalar, scratch, tables  # noqa: F401
from tests.test_relax_storage import GAME_DATA, RELAX_TABLES, relax_session, relax_story

MOOD_TABLES = {"mood_checkins", "mood_settings"}


def checkin(name, user="u1", client=None, source="mood-insights", day="2026-12-20", intensity="NULL", deleted="NULL",
            mood="'calm'"):
    day_value = "NULL" if day is None else f"'{day}'"
    source_value = "NULL" if source is None else f"'{source}'"
    return ("INSERT INTO mood_checkins (id, user_id, client_id, mood, intensity, note, note_bytes, recorded_at, local_date, "
            f"time_zone, source, version, created_at, updated_at, deleted_at) VALUES ('{name}', '{user}', "
            f"'{client or name}', {mood}, {intensity}, 'Synthetic note', 14, '2026-12-20 09:00:00', {day_value}, "
            f"'Asia/Kolkata', {source_value}, 1, '2026-12-20', '2026-12-20', {deleted})")


def mood_settings(user="u1"):
    return ("INSERT INTO mood_settings (user_id, sync_enabled, generation, checkin_count, note_bytes, created_at, "
            f"updated_at) VALUES ('{user}', 1, 1, 1, 14, '2026-12-20', '2026-12-20')")


def test_upgrading_from_0006_keeps_every_existing_row_and_adds_empty_mood_tables(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "0006_diary_entries")
    execute(path, *EXISTING_DATA, *GROUP_DATA, *GAME_DATA, relax_session("r1"), relax_story("s1"), diary_entry("e1"),
            diary_settings())
    asyncio.run(session.init_db())
    assert MOOD_TABLES <= tables(path)
    assert asyncio.run(migrate.current_revision()) == "0009_auth_session_details"
    assert scalar(path, "SELECT name FROM users") == "Asha"
    assert scalar(path, "SELECT content FROM saved_memories") == "learn tabla"
    assert scalar(path, "SELECT game FROM game_matches") == "tic-tac-toe"
    assert scalar(path, "SELECT body FROM diary_entries") == "Synthetic writing"
    assert scalar(path, "SELECT entry_count FROM diary_settings") == 1
    for table, count in (("relax_sessions", 1), ("relax_stories", 1), ("chat_group_messages", 2)):
        assert scalar(path, f"SELECT COUNT(*) FROM {table}") == count
    # Nothing is copied in: check-ins reach the server only when a user chooses to save them.
    assert scalar(path, "SELECT COUNT(*) FROM mood_checkins") == 0
    assert scalar(path, "SELECT COUNT(*) FROM mood_settings") == 0


def test_a_device_check_in_id_is_unique_within_each_account_and_settings_are_one_row_per_account(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, checkin("m1", client="c-1"), mood_settings())
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, checkin("m2", client="c-1"))
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, mood_settings())
    execute(path, checkin("m3", user="u2", client="c-1"), mood_settings("u2"))
    # A deletion marker keeps its device ID, so the same check-in can't quietly be created again.
    execute(path, "UPDATE mood_checkins SET mood = NULL, intensity = NULL, note = NULL, note_bytes = 0, recorded_at = NULL, "
                  "local_date = NULL, time_zone = NULL, source = NULL, deleted_at = '2026-12-21' WHERE id = 'm1'")
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, checkin("m4", client="c-1"))
    assert scalar(path, "SELECT COUNT(*) FROM mood_checkins") == 2


def test_a_day_has_at_most_one_live_home_check_in_and_any_number_of_detailed_ones(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, checkin("h1", source="home"), checkin("d1"), checkin("d2"), checkin("d3"))
    for duplicate in (checkin("h2", source="home"), checkin("h3", source="legacy-home")):
        with pytest.raises(sqlite3.IntegrityError):
            execute(path, duplicate)
    execute(path, checkin("h4", source="home", day="2026-12-21"), checkin("h5", user="u2", source="home"))
    # Once the day's Home check-in is a deletion marker, a new one can be made.
    execute(path, "UPDATE mood_checkins SET deleted_at = '2026-12-21' WHERE id = 'h1'", checkin("h6", source="legacy-home"))
    execute(path, "UPDATE mood_checkins SET mood = NULL, source = NULL, local_date = NULL WHERE id = 'h1'")
    assert scalar(path, "SELECT COUNT(*) FROM mood_checkins WHERE deleted_at IS NULL AND user_id = 'u1' "
                        "AND local_date = '2026-12-20'") == 4


def test_intensity_is_empty_or_one_to_five(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    for value in (0, 6, -1):
        with pytest.raises(sqlite3.IntegrityError):
            execute(path, checkin(f"bad{value}", intensity=str(value)))
    execute(path, checkin("none"), *(checkin(f"ok{value}", intensity=str(value)) for value in range(1, 6)))
    assert scalar(path, "SELECT COUNT(*) FROM mood_checkins WHERE intensity IS NULL") == 1


def test_new_settings_rows_start_off_at_generation_one_with_empty_totals(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, "INSERT INTO mood_settings (user_id, created_at, updated_at) VALUES ('u1', '2026-12-20', '2026-12-20')")
    assert scalar(path, "SELECT sync_enabled || ',' || generation || ',' || checkin_count || ',' || note_bytes "
                        "FROM mood_settings") == "0,1,0,0"


def test_downgrading_removes_only_the_mood_tables(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, *EXISTING_DATA, *GROUP_DATA, relax_session("r1"), diary_entry("e1"), diary_settings(), checkin("m1"),
            mood_settings())
    alembic(engine, "downgrade", "0006_diary_entries")
    assert not MOOD_TABLES & tables(path)
    assert GROUP_TABLES | RELAX_TABLES | DIARY_TABLES | {"users", "saved_memories", "game_matches"} <= tables(path)
    assert scalar(path, "SELECT COUNT(*) FROM diary_entries") == 1
    assert scalar(path, "SELECT COUNT(*) FROM relax_sessions") == 1
    assert asyncio.run(migrate.current_revision()) == "0006_diary_entries"
    alembic(engine, "upgrade", "head")          # and back again, empty
    assert scalar(path, "SELECT COUNT(*) FROM mood_checkins") == 0
    assert scalar(path, "SELECT COUNT(*) FROM diary_entries") == 1


def test_a_half_made_mood_table_stops_the_upgrade(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "0006_diary_entries")
    execute(path, "CREATE TABLE mood_checkins (id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(80), note TEXT)")
    with pytest.raises(RuntimeError, match="mood_checkins"):
        asyncio.run(session.init_db())
    assert asyncio.run(migrate.current_revision()) == "0006_diary_entries"


@pytest.mark.parametrize("constraint", ["CONSTRAINT uq_mood_checkins_client UNIQUE (user_id, client_id)",
                                        "CONSTRAINT ck_mood_checkins_intensity CHECK"])
def test_a_mood_table_without_its_constraints_stops_the_upgrade(scratch, constraint):
    path, engine = scratch
    alembic(engine, "upgrade", "head")
    created = scalar(path, "SELECT sql FROM sqlite_master WHERE name = 'mood_checkins'")
    lines = created.split("\n")
    without = "\n".join(line for line in lines if constraint not in line)
    assert without != created
    without = without.rstrip().rstrip(")").rstrip().rstrip(",") + "\n)"
    execute(path, "DROP TABLE mood_checkins", "DROP TABLE mood_settings", without,
            "UPDATE alembic_version SET version_num = '0006_diary_entries'")
    name = constraint.split()[1]
    with pytest.raises(RuntimeError, match=rf"mood_checkins.*{name}"):
        asyncio.run(session.init_db())


@pytest.mark.parametrize("index", ["ix_mood_checkins_deleted_at", "uq_mood_checkins_home_day"])
def test_an_interrupted_upgrade_gets_its_missing_index_on_the_next_run(scratch, index):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, f"DROP INDEX {index}", "UPDATE alembic_version SET version_num = '0006_diary_entries'")
    asyncio.run(session.init_db())
    assert asyncio.run(migrate.current_revision()) == "0009_auth_session_details"
    assert scalar(path, f"SELECT count(*) FROM sqlite_master WHERE name = '{index}'") == 1
    if index == "uq_mood_checkins_home_day":
        execute(path, checkin("h1", source="home"))
        with pytest.raises(sqlite3.IntegrityError):
            execute(path, checkin("h2", source="home"))


def test_the_migration_matches_the_models(scratch):
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext
    from app.db.models import Base

    path, engine = scratch
    asyncio.run(session.init_db())

    async def differences():
        async with engine.connect() as connection:
            return await connection.run_sync(lambda conn: (
                compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata),
                {index["name"] for table in MOOD_TABLES for index in inspect(conn).get_indexes(table)},
                {unique["name"] for table in MOOD_TABLES for unique in inspect(conn).get_unique_constraints(table)},
                {check["name"] for table in MOOD_TABLES for check in inspect(conn).get_check_constraints(table)},
                [key for table in MOOD_TABLES for key in inspect(conn).get_foreign_keys(table)]))
    found, indexes, uniques, checks, foreign_keys = asyncio.run(differences())
    assert found == [] and foreign_keys == []
    assert indexes == {"ix_mood_checkins_user_listing", "ix_mood_checkins_deleted_at", "uq_mood_checkins_home_day"}
    assert uniques == {"uq_mood_checkins_client"}
    assert checks == {"ck_mood_checkins_intensity"}
    partial = scalar(path, "SELECT sql FROM sqlite_master WHERE name = 'uq_mood_checkins_home_day'")
    assert "UNIQUE" in partial and "WHERE source IN ('home', 'legacy-home') AND deleted_at IS NULL" in partial
