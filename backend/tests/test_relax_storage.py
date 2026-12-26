"""Migration 0005: the two Relax Together tables, an upgrade that keeps every existing row, database-level
uniqueness, and a downgrade that removes only Relax Together data. Every database here is a throwaway file."""
import asyncio
import sqlite3

import pytest
from sqlalchemy import inspect

from app.db import migrate, session
from tests.test_group_chats_storage import EXISTING_DATA, GROUP_DATA, GROUP_TABLES, alembic, execute, scalar, scratch, tables  # noqa: F401

RELAX_TABLES = {"relax_sessions", "relax_stories"}
GAME_DATA = (
    "INSERT INTO game_matches (id, user_id, game, difficulty, status, state, commentary, version, chat_turns, created_at, "
    "updated_at) VALUES ('g-1', 'u1', 'tic-tac-toe', 'easy', 'active', '{}', '{}', 1, 0, '2026-12-01', '2026-12-01')",
)


def relax_session(name, user="u1", slot="1", request="NULL", status="running"):
    return ("INSERT INTO relax_sessions (id, user_id, activity, environment, language, status, config, state, elapsed_ms, "
            f"open_slot, version, request_id, created_at, updated_at) VALUES ('{name}', '{user}', 'focus', 'rainy-window', "
            f"'english', '{status}', '{{}}', '{{}}', 0, {slot}, 1, {request}, '2026-12-23', '2026-12-23')")


def relax_story(name, user="u1", request="req-1"):
    return ("INSERT INTO relax_stories (id, user_id, status, language, theme, ages, request_id, created_at, expires_at) "
            f"VALUES ('{name}', '{user}', 'pending', 'english', 'moon', 'all', '{request}', '2026-12-23', '2027-01-22')")


def test_upgrading_from_0004_keeps_every_existing_row(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "0004_group_chats")
    execute(path, *EXISTING_DATA, *GROUP_DATA, *GAME_DATA)
    asyncio.run(session.init_db())
    assert RELAX_TABLES <= tables(path)
    assert asyncio.run(migrate.current_revision()) == "0009_auth_session_details"
    assert scalar(path, "SELECT name FROM users") == "Asha"
    assert scalar(path, "SELECT content FROM saved_memories") == "learn tabla"
    assert scalar(path, "SELECT game FROM game_matches") == "tic-tac-toe"
    for table, count in (("chat_groups", 1), ("chat_group_messages", 2), ("chat_group_memories", 1)):
        assert scalar(path, f"SELECT COUNT(*) FROM {table}") == count


def test_group_foreign_keys_still_cascade_after_the_upgrade(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, *EXISTING_DATA, *GROUP_DATA, relax_session("r1"))
    execute(path, "DELETE FROM chat_groups WHERE id = 'g1'", foreign_keys=True)
    assert all(scalar(path, f"SELECT COUNT(*) FROM {table}") == 0 for table in GROUP_TABLES)
    assert scalar(path, "SELECT COUNT(*) FROM relax_sessions") == 1       # no link between the two features


def test_one_unfinished_session_per_account_is_enforced_by_the_database(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, relax_session("open-1"))
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, relax_session("open-2"))
    # Finished sessions (no slot) are unlimited, and another account has its own slot.
    execute(path, relax_session("done-1", slot="NULL", status="completed"),
            relax_session("done-2", slot="NULL", status="ended"), relax_session("other", user="u2"))
    assert scalar(path, "SELECT COUNT(*) FROM relax_sessions") == 4


def test_request_ids_are_unique_within_each_account(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, relax_session("a", slot="NULL", status="ended", request="'req-x-1234'"),
            relax_story("s1"), relax_story("s2", user="u2"))
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, relax_session("b", slot="NULL", status="ended", request="'req-x-1234'"))
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, relax_story("s3"))
    execute(path, relax_session("c", user="u2", slot="NULL", status="ended", request="'req-x-1234'"))


def test_downgrading_removes_only_the_relax_tables(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, *EXISTING_DATA, *GROUP_DATA, relax_session("r1"), relax_story("s1"))
    alembic(engine, "downgrade", "0004_group_chats")
    assert not RELAX_TABLES & tables(path)
    assert GROUP_TABLES | {"users", "saved_memories", "game_matches"} <= tables(path)
    assert scalar(path, "SELECT COUNT(*) FROM chat_group_messages") == 2
    assert asyncio.run(migrate.current_revision()) == "0004_group_chats"
    alembic(engine, "upgrade", "head")          # and back again, empty
    assert scalar(path, "SELECT COUNT(*) FROM relax_sessions") == 0


def test_a_half_made_relax_table_stops_the_upgrade(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "0004_group_chats")
    execute(path, "CREATE TABLE relax_sessions (id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(80))")
    with pytest.raises(RuntimeError, match="relax_sessions"):
        asyncio.run(session.init_db())
    assert asyncio.run(migrate.current_revision()) == "0004_group_chats"


def test_a_relax_table_without_its_open_slot_constraint_stops_the_upgrade(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "head")
    columns = scalar(path, "SELECT sql FROM sqlite_master WHERE name = 'relax_sessions'")
    without = columns.replace("CONSTRAINT uq_relax_sessions_open UNIQUE (user_id, open_slot)", "").rstrip().rstrip(")").rstrip().rstrip(",") + ")"
    execute(path, "DROP TABLE relax_sessions", "DROP TABLE relax_stories", without,
            "UPDATE alembic_version SET version_num = '0004_group_chats'")
    with pytest.raises(RuntimeError, match=r"relax_sessions.*uq_relax_sessions_open"):
        asyncio.run(session.init_db())


def test_an_interrupted_upgrade_gets_its_missing_index_on_the_next_run(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, "DROP INDEX ix_relax_stories_expires_at", "UPDATE alembic_version SET version_num = '0004_group_chats'")
    asyncio.run(session.init_db())
    assert asyncio.run(migrate.current_revision()) == "0009_auth_session_details"
    assert scalar(path, "SELECT count(*) FROM sqlite_master WHERE name = 'ix_relax_stories_expires_at'") == 1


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
                {index["name"] for table in RELAX_TABLES for index in inspect(conn).get_indexes(table)},
                {unique["name"] for table in RELAX_TABLES for unique in inspect(conn).get_unique_constraints(table)},
                [key for table in RELAX_TABLES for key in inspect(conn).get_foreign_keys(table)]))
    found, indexes, uniques, foreign_keys = asyncio.run(differences())
    assert found == [] and foreign_keys == []
    assert indexes == {"ix_relax_sessions_user_status_updated", "ix_relax_stories_user_status_created",
                       "ix_relax_stories_expires_at"}
    assert uniques == {"uq_relax_sessions_request", "uq_relax_sessions_open", "uq_relax_stories_request"}
