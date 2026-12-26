"""Migration 0006: My Diary's two tables, an upgrade that keeps every existing row and copies nothing in,
database-level uniqueness, and a downgrade that removes only cloud journal data. Every database here is
a throwaway file and every entry is synthetic."""
import asyncio
import sqlite3

import pytest
from sqlalchemy import inspect

from app.db import migrate, session
from tests.test_group_chats_storage import EXISTING_DATA, GROUP_DATA, GROUP_TABLES, alembic, execute, scalar, scratch, tables  # noqa: F401
from tests.test_relax_storage import GAME_DATA, RELAX_TABLES, relax_session, relax_story

DIARY_TABLES = {"diary_entries", "diary_settings"}


def diary_entry(name, user="u1", client="c-1", deleted="NULL"):
    return ("INSERT INTO diary_entries (id, user_id, client_id, title, body, journal_date, mood, tags, content_bytes, "
            f"version, created_at, updated_at, deleted_at) VALUES ('{name}', '{user}', '{client}', 'A title', "
            f"'Synthetic writing', '2026-12-20', 'calm', '[]', 24, 1, '2026-12-20', '2026-12-20', {deleted})")


def diary_settings(user="u1"):
    return ("INSERT INTO diary_settings (user_id, sync_enabled, generation, entry_count, content_bytes, created_at, "
            f"updated_at) VALUES ('{user}', 1, 1, 1, 24, '2026-12-20', '2026-12-20')")


def test_upgrading_from_0005_keeps_every_existing_row_and_adds_empty_diary_tables(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "0005_relax_sessions")
    execute(path, *EXISTING_DATA, *GROUP_DATA, *GAME_DATA, relax_session("r1"), relax_story("s1"))
    asyncio.run(session.init_db())
    assert DIARY_TABLES <= tables(path)
    assert asyncio.run(migrate.current_revision()) == "0009_auth_session_details"
    assert scalar(path, "SELECT name FROM users") == "Asha"
    assert scalar(path, "SELECT content FROM saved_memories") == "learn tabla"
    assert scalar(path, "SELECT game FROM game_matches") == "tic-tac-toe"
    assert scalar(path, "SELECT COUNT(*) FROM relax_sessions") == 1
    assert scalar(path, "SELECT COUNT(*) FROM relax_stories") == 1
    for table, count in (("chat_groups", 1), ("chat_group_messages", 2), ("chat_group_memories", 1)):
        assert scalar(path, f"SELECT COUNT(*) FROM {table}") == count
    # Nothing is copied in: device entries reach the server only when a user chooses to save them.
    assert scalar(path, "SELECT COUNT(*) FROM diary_entries") == 0
    assert scalar(path, "SELECT COUNT(*) FROM diary_settings") == 0


def test_a_device_entry_id_is_unique_within_each_account_and_settings_are_one_row_per_account(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, diary_entry("e1"), diary_settings())
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, diary_entry("e2"))                       # same account, same device ID
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, diary_settings())
    execute(path, diary_entry("e3", user="u2"), diary_settings("u2"))
    assert scalar(path, "SELECT COUNT(*) FROM diary_entries") == 2
    # A deletion marker keeps its device ID, so the same entry can't quietly be created again.
    execute(path, "UPDATE diary_entries SET title = NULL, body = NULL, journal_date = NULL, mood = NULL, tags = NULL, "
                  "content_bytes = 0, deleted_at = '2026-12-21' WHERE id = 'e1'")
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, diary_entry("e4"))


def test_new_settings_rows_start_off_at_generation_one_with_empty_totals(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, "INSERT INTO diary_settings (user_id, created_at, updated_at) VALUES ('u1', '2026-12-20', '2026-12-20')")
    assert scalar(path, "SELECT sync_enabled || ',' || generation || ',' || entry_count || ',' || content_bytes "
                        "FROM diary_settings") == "0,1,0,0"


def test_downgrading_removes_only_the_diary_tables(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, *EXISTING_DATA, *GROUP_DATA, relax_session("r1"), diary_entry("e1"), diary_settings())
    alembic(engine, "downgrade", "0005_relax_sessions")
    assert not DIARY_TABLES & tables(path)
    assert GROUP_TABLES | RELAX_TABLES | {"users", "saved_memories", "game_matches"} <= tables(path)
    assert scalar(path, "SELECT COUNT(*) FROM relax_sessions") == 1
    assert scalar(path, "SELECT COUNT(*) FROM chat_group_messages") == 2
    assert asyncio.run(migrate.current_revision()) == "0005_relax_sessions"
    alembic(engine, "upgrade", "head")          # and back again, empty
    assert scalar(path, "SELECT COUNT(*) FROM diary_entries") == 0


def test_a_half_made_diary_table_stops_the_upgrade(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "0005_relax_sessions")
    execute(path, "CREATE TABLE diary_entries (id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(80), body TEXT)")
    with pytest.raises(RuntimeError, match="diary_entries"):
        asyncio.run(session.init_db())
    assert asyncio.run(migrate.current_revision()) == "0005_relax_sessions"


def test_a_diary_table_without_its_client_constraint_stops_the_upgrade(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "head")
    columns = scalar(path, "SELECT sql FROM sqlite_master WHERE name = 'diary_entries'")
    without = columns.replace("CONSTRAINT uq_diary_entries_client UNIQUE (user_id, client_id)", "").rstrip().rstrip(")").rstrip().rstrip(",") + ")"
    assert without != columns
    execute(path, "DROP TABLE diary_entries", "DROP TABLE diary_settings", without,
            "UPDATE alembic_version SET version_num = '0005_relax_sessions'")
    with pytest.raises(RuntimeError, match=r"diary_entries.*uq_diary_entries_client"):
        asyncio.run(session.init_db())


def test_an_interrupted_upgrade_gets_its_missing_index_on_the_next_run(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, "DROP INDEX ix_diary_entries_deleted_at", "UPDATE alembic_version SET version_num = '0005_relax_sessions'")
    asyncio.run(session.init_db())
    assert asyncio.run(migrate.current_revision()) == "0009_auth_session_details"
    assert scalar(path, "SELECT count(*) FROM sqlite_master WHERE name = 'ix_diary_entries_deleted_at'") == 1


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
                {index["name"] for table in DIARY_TABLES for index in inspect(conn).get_indexes(table)},
                {unique["name"] for table in DIARY_TABLES for unique in inspect(conn).get_unique_constraints(table)},
                [key for table in DIARY_TABLES for key in inspect(conn).get_foreign_keys(table)]))
    found, indexes, uniques, foreign_keys = asyncio.run(differences())
    assert found == [] and foreign_keys == []
    assert indexes == {"ix_diary_entries_user_listing", "ix_diary_entries_deleted_at"}
    assert uniques == {"uq_diary_entries_client"}
