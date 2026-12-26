"""Migration 0004: the five Group Chats tables, upgrades that keep data, and a downgrade that removes
only Group Chats data. Every database here is a throwaway file."""
import asyncio
import sqlite3
from contextlib import closing

import pytest
from alembic import command
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import migrate, session

GROUP_TABLES = {"chat_groups", "chat_group_members", "chat_group_messages", "chat_group_images", "chat_group_memories"}


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    path = tmp_path / "scratch.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
    monkeypatch.setattr(session, "engine", engine)
    yield path, engine
    asyncio.run(engine.dispose())


def alembic(engine, action, revision):
    async def go():
        async with engine.begin() as connection:
            await connection.run_sync(lambda conn: getattr(command, action)(migrate.alembic_config(conn), revision))
    asyncio.run(go())


def tables(path) -> set[str]:
    with closing(sqlite3.connect(path)) as connection:
        return {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def execute(path, *statements, foreign_keys=False):
    with closing(sqlite3.connect(path)) as connection:
        if foreign_keys:
            connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            for statement in statements:
                connection.execute(statement)


def scalar(path, query):
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute(query).fetchone()[0]


EXISTING_DATA = (
    "INSERT INTO users (id, name, is_adult, created_at) VALUES ('u1', 'Asha', 1, '2026-12-01 10:00:00')",
    "INSERT INTO saved_memories (id, user_id, persona, kind, content, created_at, expires_at, is_shared) "
    "VALUES ('m1', 'u1', 'maa', 'goal', 'learn tabla', '2026-12-01 10:00:00', '2027-03-01 10:00:00', 0)",
)
GROUP_DATA = (
    "INSERT INTO chat_groups (id, user_id, status, name, description, icon, tone, settings, created_at, updated_at) "
    "VALUES ('g1', 'u1', 'active', 'Home', '', 'home', 'peach', '{}', '2026-12-01', '2026-12-01')",
    "INSERT INTO chat_group_members (group_id, companion, position, context_from_seq, joined_at) "
    "VALUES ('g1', 'maa', 0, 0, '2026-12-01')",
    "INSERT INTO chat_group_messages (id, group_id, epoch, seq, sender, text, crisis, created_at) "
    "VALUES ('x1', 'g1', 1, 1, 'user', 'hi', 0, '2026-12-01')",
    "INSERT INTO chat_group_messages (id, group_id, epoch, seq, sender, companion, text, reply_to, crisis, created_at) "
    "VALUES ('x2', 'g1', 1, 2, 'companion', 'maa', 'hello', 'x1', 0, '2026-12-01')",
    "INSERT INTO chat_group_images (group_id, media_type, width, height, size, digest, data, created_at) "
    "VALUES ('g1', 'image/webp', 1, 1, 1, 'd', x'00', '2026-12-01')",
    "INSERT INTO chat_group_memories (id, group_id, kind, content, source_seq, created_at, expires_at) "
    "VALUES ('k1', 'g1', 'goal', 'learn guitar', 1, '2026-12-01', '2027-03-01')",
)


def test_upgrading_from_0003_keeps_existing_data(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "0003_game_matches")
    execute(path, *EXISTING_DATA)
    asyncio.run(session.init_db())
    assert GROUP_TABLES <= tables(path)
    assert scalar(path, "SELECT content FROM saved_memories") == "learn tabla"
    assert scalar(path, "SELECT name FROM users") == "Asha"
    assert asyncio.run(migrate.current_revision()) == "0009_auth_session_details"


def test_deleting_a_group_cascades_where_foreign_keys_are_enforced(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, *EXISTING_DATA, *GROUP_DATA)
    execute(path, "DELETE FROM chat_groups WHERE id = 'g1'", foreign_keys=True)
    for table in GROUP_TABLES:
        assert scalar(path, f"SELECT COUNT(*) FROM {table}") == 0, table
    assert scalar(path, "SELECT COUNT(*) FROM saved_memories") == 1


def test_a_reply_cannot_point_at_a_missing_message(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, *EXISTING_DATA, *GROUP_DATA[:1])
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, "INSERT INTO chat_group_messages (id, group_id, epoch, seq, sender, text, reply_to, crisis, created_at) "
                      "VALUES ('x9', 'g1', 1, 9, 'companion', 'hi', 'missing', 0, '2026-12-01')", foreign_keys=True)
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, "INSERT INTO chat_group_messages (id, group_id, epoch, seq, sender, text, crisis, created_at) "
                      "VALUES ('x8', 'g1', 1, 1, 'user', 'a', 0, '2026-12-01')",
                      "INSERT INTO chat_group_messages (id, group_id, epoch, seq, sender, text, crisis, created_at) "
                      "VALUES ('x7', 'g1', 1, 1, 'user', 'b', 0, '2026-12-01')")


def test_downgrading_removes_only_the_group_tables(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, *EXISTING_DATA, *GROUP_DATA)
    alembic(engine, "downgrade", "0003_game_matches")
    assert not GROUP_TABLES & tables(path)
    assert {"users", "saved_memories", "game_matches", "provider_usage_daily"} <= tables(path)
    assert scalar(path, "SELECT content FROM saved_memories") == "learn tabla"
    alembic(engine, "upgrade", "head")      # and back again, empty
    assert scalar(path, "SELECT COUNT(*) FROM chat_groups") == 0


def test_a_half_made_group_table_stops_the_upgrade(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "0003_game_matches")
    execute(path, "CREATE TABLE chat_groups (id VARCHAR(36) PRIMARY KEY, name VARCHAR(48))")
    with pytest.raises(RuntimeError, match="chat_groups"):
        asyncio.run(session.init_db())
    assert asyncio.run(migrate.current_revision()) == "0003_game_matches"


def test_an_interrupted_upgrade_gets_its_missing_index_on_the_next_run(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, "DROP INDEX ix_chat_group_memories_expires_at", "UPDATE alembic_version SET version_num = '0003_game_matches'")
    asyncio.run(session.init_db())
    assert asyncio.run(migrate.current_revision()) == "0009_auth_session_details"
    assert scalar(path, "SELECT count(*) FROM sqlite_master WHERE name = 'ix_chat_group_memories_expires_at'") == 1


def test_a_group_table_without_its_unique_constraint_stops_the_upgrade(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "0003_game_matches")
    execute(path, "CREATE TABLE chat_groups (id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(80) NOT NULL, template VARCHAR(16), "
            "status VARCHAR(16) NOT NULL, name VARCHAR(48) NOT NULL, description VARCHAR(160) NOT NULL, icon VARCHAR(16) NOT NULL, "
            "tone VARCHAR(16) NOT NULL, settings JSON NOT NULL, revision INTEGER NOT NULL, epoch INTEGER NOT NULL, "
            "last_seq INTEGER NOT NULL, read_seq INTEGER NOT NULL, pruned_seq INTEGER NOT NULL, active_turn VARCHAR(64), "
            "active_attempt VARCHAR(36), active_until DATETIME, request_id VARCHAR(64), last_message_at DATETIME, "
            "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, "
            "CONSTRAINT uq_chat_groups_template UNIQUE (user_id, template))")
    with pytest.raises(RuntimeError, match=r"chat_groups.*uq_chat_groups_request"):
        asyncio.run(session.init_db())
    assert asyncio.run(migrate.current_revision()) == "0003_game_matches"


def test_the_migration_matches_the_models_on_a_fresh_database(scratch):
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext
    from app.db.models import Base

    path, engine = scratch
    asyncio.run(session.init_db())

    async def differences():
        async with engine.connect() as connection:
            return await connection.run_sync(lambda conn: (
                compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata),
                {index["name"] for table in GROUP_TABLES for index in inspect(conn).get_indexes(table)},
                {unique["name"] for table in GROUP_TABLES for unique in inspect(conn).get_unique_constraints(table)}))
    found, indexes, uniques = asyncio.run(differences())
    assert found == []
    assert {"ix_chat_groups_user_status_activity", "ix_chat_group_messages_reply_to",
            "ix_chat_group_memories_group_created", "ix_chat_group_memories_expires_at"} <= indexes
    assert {"uq_chat_groups_template", "uq_chat_groups_request", "uq_chat_group_members_companion",
            "uq_chat_group_messages_seq", "uq_chat_group_messages_turn"} <= uniques
