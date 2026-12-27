"""Migration 0012: the deployment-ledger binding (docs/DEPLOYMENT.md#migration-0012). An upgrade from a populated
0011 that changes no existing row and adds one empty table, the table's own rules (one row, a named deployment,
a watermark that can't go negative), a second run that accepts a table made earlier and refuses a half-made one,
and a downgrade refused while a binding exists. Every database is a throwaway file and every row synthetic."""
import asyncio
import sqlite3

import pytest
from sqlalchemy import inspect

from app.db import migrate, session
from tests.test_deletion_migrations import SESSION, deletion, thread
from tests.test_diary_storage import diary_entry, diary_settings
from tests.test_group_chats_storage import EXISTING_DATA, GROUP_DATA, alembic, execute, scalar, scratch, tables  # noqa: F401
from tests.test_moods_storage import checkin, mood_settings
from tests.test_relax_storage import GAME_DATA, relax_session, relax_story

HEAD = "0012_deployment_ledger"
PREVIOUS = "0011_account_deletions"
CHECKS = {"ck_deployment_ledger_singleton", "ck_deployment_ledger_deployment", "ck_deployment_ledger_head"}


def binding(row_id=1, deployment="saathi-test", head="NULL", head_hash="'" + "c" * 64 + "'"):
    columns = "id, deployment_id, ledger_id, ledger_path, requires_mount, head_hash, bound_at, updated_at"
    values = (f"{row_id}, '{deployment}', '00000000-0000-4000-8000-000000000001', '/srv/ledger/deletions.log', 1, "
              f"{head_hash}, '2026-12-27', '2026-12-27'")
    if head != "NULL":
        columns, values = columns + ", head_seq", values + f", {head}"
    return f"INSERT INTO deployment_ledger ({columns}) VALUES ({values})"


def revision():
    return asyncio.run(migrate.current_revision())


def test_upgrading_from_0011_keeps_every_row_and_adds_one_empty_table(scratch):
    path, engine = scratch
    alembic(engine, "upgrade", PREVIOUS)
    execute(path, *EXISTING_DATA, *GROUP_DATA, *GAME_DATA, relax_session("r1"), relax_story("s1"), diary_entry("e1"),
            diary_settings(), checkin("m1"), mood_settings(), SESSION, thread(),
            deletion(status="completed", stage="done", provider="deleted", completed="'2026-12-21'"))
    before = {table: scalar(path, f"SELECT COUNT(*) FROM {table}") for table in tables(path) - {"alembic_version"}}
    asyncio.run(session.init_db())
    assert revision() == HEAD and tables(path) - set(before) == {"alembic_version", "deployment_ledger"}
    assert {table: scalar(path, f"SELECT COUNT(*) FROM {table}") for table in before} == before
    assert scalar(path, "SELECT status FROM account_deletions") == "completed"
    assert scalar(path, "SELECT COUNT(*) FROM deployment_ledger") == 0, "nothing is backfilled"


def test_a_fresh_database_gets_the_table_with_its_named_rules(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    assert revision() == HEAD

    async def checks():
        async with engine.connect() as connection:
            return await connection.run_sync(lambda conn: {
                check["name"] for check in inspect(conn).get_check_constraints("deployment_ledger")})
    assert asyncio.run(checks()) == CHECKS


def test_the_binding_is_a_single_row_with_a_named_deployment_and_a_watermark_from_zero(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, binding())
    assert scalar(path, "SELECT head_seq FROM deployment_ledger") == 0
    for refused in (binding(), binding(row_id=2)):
        with pytest.raises(sqlite3.IntegrityError):
            execute(path, refused)
    execute(path, "DELETE FROM deployment_ledger")
    for refused in (binding(deployment=""), binding(head="-1"), binding(head_hash="NULL"), binding(row_id=0)):
        with pytest.raises(sqlite3.IntegrityError):
            execute(path, refused)
    assert scalar(path, "SELECT COUNT(*) FROM deployment_ledger") == 0


def test_a_table_made_earlier_is_accepted_and_a_half_made_one_stops_the_upgrade(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, f"UPDATE alembic_version SET version_num = '{PREVIOUS}'")
    asyncio.run(session.init_db())                         # an interrupted upgrade: the table is already there
    assert revision() == HEAD
    execute(path, "DROP TABLE deployment_ledger",
            "CREATE TABLE deployment_ledger (id SMALLINT PRIMARY KEY, deployment_id VARCHAR(64) NOT NULL)",
            f"UPDATE alembic_version SET version_num = '{PREVIOUS}'")
    with pytest.raises(RuntimeError, match="deployment_ledger exists but doesn't match"):
        asyncio.run(session.init_db())
    assert revision() == PREVIOUS


def test_downgrading_is_refused_while_the_database_is_bound(scratch):
    path, engine = scratch
    asyncio.run(session.init_db())
    execute(path, *EXISTING_DATA, binding(head="7"))
    with pytest.raises(RuntimeError, match="bound to a deletion ledger"):
        alembic(engine, "downgrade", PREVIOUS)
    assert revision() == HEAD and scalar(path, "SELECT head_seq FROM deployment_ledger") == 7
    execute(path, "DELETE FROM deployment_ledger")
    alembic(engine, "downgrade", PREVIOUS)
    assert revision() == PREVIOUS and "deployment_ledger" not in tables(path)
    assert scalar(path, "SELECT COUNT(*) FROM users") == 1
    alembic(engine, "upgrade", "head")
    assert revision() == HEAD and scalar(path, "SELECT COUNT(*) FROM deployment_ledger") == 0
