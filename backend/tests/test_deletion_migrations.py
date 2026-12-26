"""Migrations 0010 and 0011: the conversation registry and the account deletion record. An upgrade from 0009
that keeps every existing row and adds two empty tables, the database's own rules for both, a second run that
finishes an interrupted upgrade, refusal of a half-made table, recovery after a failed upgrade, downgrades
refused while they would lift a fence or lose track of deleted context, and no drift from the models.
Adopting existing conversations happens at startup, not here (test_conversation_context). Every database here
is a throwaway file and every row is synthetic."""
import asyncio
import sqlite3

import pytest
from sqlalchemy import inspect

from app.db import migrate, session
from tests.test_diary_storage import diary_entry, diary_settings
from tests.test_group_chats_storage import EXISTING_DATA, GROUP_DATA, alembic, execute, scalar, scratch, tables  # noqa: F401
from tests.test_moods_storage import checkin, mood_settings
from tests.test_relax_storage import GAME_DATA, relax_session, relax_story

HEAD = "0011_account_deletions"
NEW_TABLES = {"conversation_threads", "account_deletions"}
SESSION = ("INSERT INTO auth_sessions (token_hash, user_id, email, expires_at, created_at, last_seen_at, client_label) "
           "VALUES ('" + "a" * 64 + "', 'u1', 'asha@example.test', '2027-01-30', '2026-12-20', '2026-12-21', 'Firefox on Linux')")


def thread(key="u1:friend:c1", user="u1", generation=1, deleted=0, purged=0):
    return ("INSERT INTO conversation_threads (thread_key, user_id, history_key, generation, deleted_generation, "
            f"purged_generation, created_at, updated_at) VALUES ('{key}', '{user}', 'friend', {generation}, {deleted}, "
            f"{purged}, '2026-12-20', '2026-12-20')")


def deletion(user="u1", deletion_id="d-1", token="b" * 64, status="pending", stage="accept", provider="pending",
             completed="NULL", attempts=0):
    return ("INSERT INTO account_deletions (user_id, deletion_id, status, stage, attempts, provider_status, "
            f"status_token_hash, requested_at, next_run_at, updated_at, completed_at) VALUES ('{user}', '{deletion_id}', "
            f"'{status}', '{stage}', {attempts}, '{provider}', '{token}', '2026-12-20', '2026-12-20', '2026-12-20', {completed})")


def revision():
    return asyncio.run(migrate.current_revision())


def test_upgrading_from_0009_keeps_every_existing_row_and_adds_two_empty_tables(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", "0009_auth_session_details")
    execute(path, *EXISTING_DATA, *GROUP_DATA, *GAME_DATA, relax_session("r1"), relax_story("s1"), diary_entry("e1"),
            diary_settings(), checkin("m1"), mood_settings(), SESSION)
    before = {table: scalar(path, f"SELECT COUNT(*) FROM {table}") for table in tables(path) - {"alembic_version"}}
    asyncio.run(session.init_db())
    assert revision() == HEAD and NEW_TABLES <= tables(path)
    assert {table: scalar(path, f"SELECT COUNT(*) FROM {table}") for table in before} == before
    assert scalar(path, "SELECT name FROM users") == "Asha"
    assert scalar(path, "SELECT client_label FROM auth_sessions") == "Firefox on Linux"
    assert scalar(path, "SELECT content FROM saved_memories") == "learn tabla"
    # Nothing is backfilled: conversations are adopted from the checkpoint store when the backend starts, and
    # a deletion record exists only once an account asks for one.
    assert scalar(path, "SELECT COUNT(*) FROM conversation_threads") == 0
    assert scalar(path, "SELECT COUNT(*) FROM account_deletions") == 0


@pytest.mark.parametrize("generation,deleted,purged", [(0, 0, 0), (1, 2, 0), (2, 1, 2), (1, 0, -1)])
def test_a_conversation_cant_purge_more_than_it_deleted_or_delete_more_than_it_started(scratch, generation, deleted, purged):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, thread(generation=3, deleted=2, purged=1))
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, thread(key="u1:friend:c2", generation=generation, deleted=deleted, purged=purged))
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, thread())                         # one row per thread key


def test_new_registry_rows_start_at_generation_one_with_nothing_deleted(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, "INSERT INTO conversation_threads (thread_key, user_id, history_key, created_at, updated_at) "
                  "VALUES ('u1:friend', 'u1', 'friend', '2026-12-20', '2026-12-20')")
    assert scalar(path, "SELECT generation || ',' || deleted_generation || ',' || purged_generation "
                        "FROM conversation_threads") == "1,0,0"


@pytest.mark.parametrize("values", [
    {"status": "deleting"}, {"stage": "later"}, {"provider": "gone"}, {"attempts": -1},
    {"status": "completed"},                                    # completed needs its time
    {"completed": "'2026-12-21'"},                              # and only completed has one
])
def test_a_deletion_record_holds_only_known_states(scratch, values):
    path, engine = scratch
    asyncio.run(session.init_db())
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, deletion(**values))
    execute(path, deletion(status="completed", stage="done", provider="deleted", completed="'2026-12-21'"))
    assert scalar(path, "SELECT status || ',' || stage FROM account_deletions") == "completed,done"


@pytest.mark.parametrize("second", [deletion(deletion_id="d-2", token="c" * 64),      # same account
                                    deletion(user="u2", token="c" * 64),               # same deletion ID
                                    deletion(user="u2", deletion_id="d-2")])           # same status token
def test_an_account_a_deletion_id_and_a_status_token_each_have_one_record(scratch, second):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, deletion())
    with pytest.raises(sqlite3.IntegrityError):
        execute(path, second)


def test_new_deletion_records_start_pending_at_the_first_stage(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, "INSERT INTO account_deletions (user_id, deletion_id, status_token_hash, requested_at, next_run_at, "
                  "updated_at) VALUES ('u1', 'd-1', '" + "b" * 64 + "', '2026-12-20', '2026-12-20', '2026-12-20')")
    assert scalar(path, "SELECT status || ',' || stage || ',' || attempts || ',' || provider_status || ',' || "
                        "ifnull(claim_id, '-') FROM account_deletions") == "pending,accept,0,pending,-"


@pytest.mark.parametrize("index,earlier", [("ix_conversation_threads_user_id", "0009_auth_session_details"),
                                           ("ix_conversation_threads_unpurged", "0009_auth_session_details"),
                                           ("ix_account_deletions_due", "0010_conversation_threads"),
                                           ("ix_account_deletions_completed", "0010_conversation_threads")])
def test_an_interrupted_upgrade_gets_its_missing_index_on_the_next_run(scratch, index, earlier):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, thread(), deletion(), f"DROP INDEX {index}", f"UPDATE alembic_version SET version_num = '{earlier}'")
    asyncio.run(session.init_db())
    assert revision() == HEAD
    assert scalar(path, f"SELECT count(*) FROM sqlite_master WHERE name = '{index}'") == 1
    assert scalar(path, "SELECT COUNT(*) FROM conversation_threads") == scalar(path, "SELECT COUNT(*) FROM account_deletions") == 1


@pytest.mark.parametrize("table,partial", [
    ("conversation_threads", "CREATE TABLE conversation_threads (thread_key VARCHAR(320) PRIMARY KEY, user_id VARCHAR(80))"),
    ("account_deletions", "CREATE TABLE account_deletions (user_id VARCHAR(80) PRIMARY KEY, deletion_id VARCHAR(36))"),
])
def test_a_half_made_table_stops_the_upgrade_and_a_later_run_recovers(scratch, table, partial):
    path, engine = scratch
    alembic(engine, "upgrade", "0009_auth_session_details")
    execute(path, *EXISTING_DATA, partial)
    with pytest.raises(RuntimeError, match=rf"{table}.*missing columns"):
        asyncio.run(session.init_db())
    # The upgrade is one transaction, so the recorded revision stays at 0009. SQLite has already kept 0010's
    # table when 0011 is the one that stops; the next run accepts it because it has exactly the right shape.
    assert revision() == "0009_auth_session_details"
    if table == "account_deletions":
        assert "conversation_threads" in tables(path)
    assert scalar(path, "SELECT name FROM users") == "Asha"
    execute(path, f"DROP TABLE {table}")
    asyncio.run(session.init_db())
    assert revision() == HEAD and NEW_TABLES <= tables(path)


@pytest.mark.parametrize("table,constraint", [
    ("conversation_threads", "CONSTRAINT ck_conversation_threads_generations CHECK"),
    ("account_deletions", "CONSTRAINT ck_account_deletions_completed CHECK"),
    ("account_deletions", "CONSTRAINT uq_account_deletions_status_token UNIQUE"),
])
def test_a_table_without_its_constraints_stops_the_upgrade(scratch, table, constraint):
    path, engine = scratch
    alembic(engine, "upgrade", "head")
    created = scalar(path, f"SELECT sql FROM sqlite_master WHERE name = '{table}'")
    # The generations check spans two lines in SQLite's copy of the statement.
    lines, kept, skipping = created.split("\n"), [], False
    for line in lines:
        if constraint in line:
            skipping = not line.rstrip().endswith((",", ")"))
            continue
        if skipping:
            skipping = not line.rstrip().endswith(",")
            continue
        kept.append(line)
    without = "\n".join(kept).rstrip().rstrip(")").rstrip().rstrip(",") + "\n)"
    assert without != created and constraint.split()[1] not in without
    earlier = "0009_auth_session_details" if table == "conversation_threads" else "0010_conversation_threads"
    execute(path, "DROP TABLE account_deletions", *(["DROP TABLE conversation_threads"] if table == "conversation_threads" else []),
            without, f"UPDATE alembic_version SET version_num = '{earlier}'")
    with pytest.raises(RuntimeError, match=rf"{table}.*{constraint.split()[1]}"):
        asyncio.run(session.init_db())


def test_downgrading_0011_is_refused_while_any_deletion_record_exists(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, *EXISTING_DATA, thread(), deletion(status="completed", stage="done", provider="deleted",
                                                     completed="'2026-12-21'"))
    with pytest.raises(RuntimeError, match="1 account deletion record"):
        alembic(engine, "downgrade", "0010_conversation_threads")
    assert revision() == HEAD and scalar(path, "SELECT COUNT(*) FROM account_deletions") == 1
    execute(path, "DELETE FROM account_deletions")
    alembic(engine, "downgrade", "0010_conversation_threads")
    assert revision() == "0010_conversation_threads"
    assert "account_deletions" not in tables(path) and scalar(path, "SELECT COUNT(*) FROM conversation_threads") == 1
    assert scalar(path, "SELECT COUNT(*) FROM users") == 1


@pytest.mark.parametrize("generation,deleted,purged", [(2, 1, 1), (1, 1, 0), (3, 2, 2)])
def test_downgrading_0010_is_refused_while_context_waits_for_purging_or_a_conversation_was_restarted(
        scratch, generation, deleted, purged):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, thread(), thread(key="u1:papa:x", generation=generation, deleted=deleted, purged=purged))
    with pytest.raises(RuntimeError, match="1 conversation"):
        alembic(engine, "downgrade", "0009_auth_session_details")
    # 0011 came off first, but its drop rolls back with the refusal: the schema matches the recorded revision.
    assert revision() == HEAD and NEW_TABLES <= tables(path)
    assert scalar(path, "SELECT COUNT(*) FROM conversation_threads") == 2
    alembic(engine, "downgrade", "0010_conversation_threads")        # 0011 alone still can
    assert revision() == "0010_conversation_threads" and "account_deletions" not in tables(path)


def test_downgrading_to_0009_drops_only_the_two_new_tables(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, *EXISTING_DATA, *GROUP_DATA, diary_entry("e1"), diary_settings(), checkin("m1"), mood_settings(), SESSION,
            thread(), thread(key="u1:papa", deleted=1, purged=1))         # deleted, and verified empty
    alembic(engine, "downgrade", "0009_auth_session_details")
    assert revision() == "0009_auth_session_details" and not NEW_TABLES & tables(path)
    for table in ("users", "saved_memories", "chat_groups", "diary_entries", "mood_checkins", "auth_sessions"):
        assert scalar(path, f"SELECT COUNT(*) FROM {table}") == 1, table
    alembic(engine, "upgrade", "head")              # and back again, empty: startup adopts the threads again
    assert scalar(path, "SELECT COUNT(*) FROM conversation_threads") == 0


def test_the_migrations_match_the_models(scratch):
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext
    from app.db.models import Base

    path, engine = scratch
    asyncio.run(session.init_db())

    async def differences():
        async with engine.connect() as connection:
            return await connection.run_sync(lambda conn: (
                compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata),
                {index["name"] for table in NEW_TABLES for index in inspect(conn).get_indexes(table)},
                {unique["name"] for table in NEW_TABLES for unique in inspect(conn).get_unique_constraints(table)},
                {check["name"] for table in NEW_TABLES for check in inspect(conn).get_check_constraints(table)},
                [key for table in NEW_TABLES for key in inspect(conn).get_foreign_keys(table)]))
    found, indexes, uniques, checks, foreign_keys = asyncio.run(differences())
    assert found == [] and foreign_keys == []
    assert indexes == {"ix_conversation_threads_user_id", "ix_conversation_threads_unpurged",
                       "ix_account_deletions_due", "ix_account_deletions_completed"}
    assert uniques == {"uq_account_deletions_deletion_id", "uq_account_deletions_status_token"}
    assert checks == {"ck_conversation_threads_generations", "ck_account_deletions_status", "ck_account_deletions_stage",
                      "ck_account_deletions_provider", "ck_account_deletions_completed", "ck_account_deletions_attempts"}
    assert "WHERE purged_generation < deleted_generation" in scalar(
        path, "SELECT sql FROM sqlite_master WHERE name = 'ix_conversation_threads_unpurged'")
    assert "WHERE status = 'pending'" in scalar(path, "SELECT sql FROM sqlite_master WHERE name = 'ix_account_deletions_due'")
