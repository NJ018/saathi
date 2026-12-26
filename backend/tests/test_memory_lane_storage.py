"""Migration 0008: five new columns on saved details and the `memory_settings` fence table. An upgrade that keeps
every existing row exactly (IDs, text, companion, sharing, saved and expiry dates) and invents no source, a
second run that finishes an interrupted one, refusal of a half-made settings table, and a downgrade that
keeps every saved detail. Every database here is a throwaway file and every row is synthetic."""
import asyncio

import pytest
from sqlalchemy import inspect

from app.db import migrate, session
from tests.test_diary_storage import diary_entry, diary_settings
from tests.test_group_chats_storage import EXISTING_DATA, GROUP_DATA, alembic, execute, scalar, scratch, tables  # noqa: F401
from tests.test_moods_storage import checkin, mood_settings
from tests.test_relax_storage import GAME_DATA, relax_session, relax_story

NEW_COLUMNS = {"version", "kept", "origin", "updated_at", "edited_at"}
OLD_COLUMNS = {"id", "user_id", "persona", "kind", "content", "is_shared", "created_at", "expires_at"}
INDEX = "ix_saved_memories_user_persona_created"


def columns(path, table="saved_memories"):
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(path)) as connection:
        return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}


def test_upgrading_from_0007_keeps_every_row_exactly_and_invents_no_source(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "0007_mood_checkins")
    execute(path, *EXISTING_DATA, *GROUP_DATA, *GAME_DATA, relax_session("r1"), relax_story("s1"), diary_entry("e1"),
            diary_settings(), checkin("m1"), mood_settings(),
            "INSERT INTO saved_memories (id, user_id, persona, kind, content, created_at, expires_at, is_shared) "
            "VALUES ('m2', 'u1', 'partner', 'preference', 'slow evenings', '2026-12-02 11:00:00', '2027-03-02 11:00:00', 1)")
    asyncio.run(session.init_db())
    assert asyncio.run(migrate.current_revision()) == "0009_auth_session_details"
    assert columns(path) == OLD_COLUMNS | NEW_COLUMNS and "memory_settings" in tables(path)
    assert scalar(path, "SELECT group_concat(id || '|' || user_id || '|' || persona || '|' || kind || '|' || content || '|' || "
                        "is_shared || '|' || created_at || '|' || expires_at, ';') FROM (SELECT * FROM saved_memories ORDER BY id)") == (
        "m1|u1|maa|goal|learn tabla|0|2026-12-01 10:00:00|2027-03-01 10:00:00;"
        "m2|u1|partner|preference|slow evenings|1|2026-12-02 11:00:00|2027-03-02 11:00:00")
    assert scalar(path, "SELECT group_concat(version || ',' || kept || ',' || coalesce(origin, 'NULL') || ',' || "
                        "coalesce(updated_at, 'NULL') || ',' || coalesce(edited_at, 'NULL'), ';') FROM saved_memories") == (
        "1,0,NULL,NULL,NULL;1,0,NULL,NULL,NULL")
    for table, count in (("users", 1), ("chat_group_messages", 2), ("game_matches", 1), ("relax_sessions", 1),
                         ("diary_entries", 1), ("mood_checkins", 1), ("mood_settings", 1), ("memory_settings", 0)):
        assert scalar(path, f"SELECT COUNT(*) FROM {table}") == count


def test_new_rows_get_the_defaults_older_code_relies_on(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    # Code from before 0008 inserts only the original columns.
    execute(path, EXISTING_DATA[1], "INSERT INTO memory_settings (user_id, updated_at) VALUES ('u1', '2026-12-25')")
    assert scalar(path, "SELECT version || ',' || kept FROM saved_memories") == "1,0"
    assert scalar(path, "SELECT paused || ',' || generation FROM memory_settings") == "0,0"


def test_downgrading_keeps_every_saved_detail_and_removes_only_what_0008_added(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, *EXISTING_DATA, diary_entry("e1"), checkin("m9"),
            "INSERT INTO saved_memories (id, user_id, persona, kind, content, created_at, expires_at, is_shared, version, kept, "
            "origin, updated_at, edited_at) VALUES ('k1', 'u1', 'meera', 'style', 'Hinglish is fine', '2026-12-25 09:00:00', "
            "'2027-12-25 09:00:00', 0, 3, 1, 'manual', '2026-12-25 10:00:00', '2026-12-25 10:00:00')",
            "INSERT INTO memory_settings (user_id, paused, generation, updated_at) VALUES ('u1', 1, 4, '2026-12-25')")
    alembic(engine, "downgrade", "0007_mood_checkins")
    assert columns(path) == OLD_COLUMNS and "memory_settings" not in tables(path)
    assert scalar(path, f"SELECT COUNT(*) FROM sqlite_master WHERE name = '{INDEX}'") == 0
    assert scalar(path, "SELECT group_concat(id || '|' || content || '|' || created_at || '|' || expires_at, ';') "
                        "FROM (SELECT * FROM saved_memories ORDER BY id)") == (
        "k1|Hinglish is fine|2026-12-25 09:00:00|2027-12-25 09:00:00;m1|learn tabla|2026-12-01 10:00:00|2027-03-01 10:00:00")
    for name in ("ix_saved_memories_user_id", "ix_saved_memories_persona", "ix_saved_memories_expires_at"):
        assert scalar(path, f"SELECT COUNT(*) FROM sqlite_master WHERE name = '{name}'") == 1
    assert scalar(path, "SELECT COUNT(*) FROM diary_entries") == scalar(path, "SELECT COUNT(*) FROM mood_checkins") == 1
    assert asyncio.run(migrate.current_revision()) == "0007_mood_checkins"
    alembic(engine, "upgrade", "head")          # and back again
    assert scalar(path, "SELECT group_concat(version || ',' || kept, ';') FROM saved_memories") == "1,0;1,0"
    assert scalar(path, "SELECT COUNT(*) FROM memory_settings") == 0


def test_an_interrupted_upgrade_adds_only_what_is_missing_on_the_next_run(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "0007_mood_checkins")
    execute(path, EXISTING_DATA[1], "ALTER TABLE saved_memories ADD COLUMN version INTEGER NOT NULL DEFAULT 1",
            "ALTER TABLE saved_memories ADD COLUMN kept BOOLEAN NOT NULL DEFAULT 0")
    asyncio.run(session.init_db())
    assert asyncio.run(migrate.current_revision()) == "0009_auth_session_details"
    assert columns(path) == OLD_COLUMNS | NEW_COLUMNS
    assert scalar(path, f"SELECT COUNT(*) FROM sqlite_master WHERE name = '{INDEX}'") == 1
    assert scalar(path, "SELECT content FROM saved_memories") == "learn tabla"


def test_a_half_made_settings_table_stops_the_upgrade(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "0007_mood_checkins")
    execute(path, "CREATE TABLE memory_settings (user_id VARCHAR(80) PRIMARY KEY, paused BOOLEAN)")
    with pytest.raises(RuntimeError, match="memory_settings"):
        asyncio.run(session.init_db())
    assert asyncio.run(migrate.current_revision()) == "0007_mood_checkins"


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
                {index["name"]: index["column_names"] for index in inspect(conn).get_indexes("saved_memories")},
                inspect(conn).get_foreign_keys("memory_settings"),
                inspect(conn).get_pk_constraint("memory_settings")["constrained_columns"]))
    found, indexes, foreign_keys, primary = asyncio.run(differences())
    assert found == [] and foreign_keys == [] and primary == ["user_id"]
    assert indexes[INDEX] == ["user_id", "persona", "created_at"]
