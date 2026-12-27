"""The deletion-ledger binding (migration 0012) and its watermark on a real PostgreSQL (docs/DEPLOYMENT.md).

Not part of the normal run. Same fixture and rules as tests/smoke_postgres.py: a disposable database whose name
contains "test", a schema of its own per test, never another database:

    SAATHI_TEST_POSTGRES_URL='postgresql+psycopg://user@/saathi_test?host=/path/to/socket&port=55437' \\
        python -m pytest tests/smoke_postgres_ledger.py

Covered here: the table's own rules on PostgreSQL, a downgrade refused while bound, watermark advances from
several processes at once settling on the ledger's head without ever moving back, and startup refusing an
older copy of the ledger. Every ledger is a temporary file and every row synthetic.
"""
import asyncio
import copy
import os
import shutil
from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.db import migrate, session
from app.db.models import DeploymentLedger, utcnow
from app.services import ledger_admin
from app.services.deletion_ledger import Ledger
from app.services.ledger_guard import LedgerGuard, LedgerRefused, load_binding
from tests.smoke_postgres import disposable_url, on_postgres  # noqa: F401  (the fixture)


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    folder = tmp_path / "ledger"
    folder.mkdir(mode=0o700)
    os.chmod(folder, 0o700)
    path = folder / "deletions.log"
    monkeypatch.setattr(settings, "account_deletion_ledger_path", str(path))
    return path


async def row() -> DeploymentLedger | None:
    async with session.SessionLocal() as db:
        return await db.scalar(select(DeploymentLedger))


def test_the_binding_table_keeps_its_rules_on_postgresql(on_postgres, ledger):
    async def scenario(engine):
        await ledger_admin.initialise("smoke-deployment", str(ledger), require_mount=False)
        bound = await row()
        assert (bound.id, bound.deployment_id, bound.head_seq) == (1, "smoke-deployment", 0)
        for values in ({"id": 2}, {"id": 1}):                     # one row only, whatever its id
            with pytest.raises(IntegrityError):
                async with engine.begin() as connection:
                    await connection.execute(text(
                        "INSERT INTO deployment_ledger (id, deployment_id, ledger_id, ledger_path, requires_mount, "
                        "head_hash, bound_at, updated_at) VALUES (:id, 'x', 'y', '/z', false, 'h', now(), now())"), values)
        with pytest.raises(IntegrityError):
            async with engine.begin() as connection:
                await connection.execute(text("UPDATE deployment_ledger SET head_seq = -1"))
        with pytest.raises(RuntimeError, match="bound to a deletion ledger"):
            async with engine.begin() as connection:
                await connection.run_sync(lambda sync: command.downgrade(migrate.alembic_config(sync),
                                                                         "0011_account_deletions"))
        assert await migrate.current_revision() == "0012_deployment_ledger" and await row() is not None

    on_postgres(scenario)


def test_watermark_advances_from_many_processes_settle_on_the_head_and_never_go_back(on_postgres, ledger):
    async def scenario(engine):
        await ledger_admin.initialise("smoke-deployment", str(ledger), require_mount=False)
        first = LedgerGuard()
        await first.startup()
        for _ in range(4):
            Ledger(str(ledger)).append_sync("intent", str(uuid4()), "supabase:smoke", utcnow())
        stale = copy.deepcopy(first.seen)                         # a process that read the ledger before them
        guards = [LedgerGuard() for _ in range(8)]                # eight processes, each its own connections
        for each in guards:
            await each.startup()
        await asyncio.gather(*(each.advance_to_head() for each in guards))
        assert (await row()).head_seq == 4

        first.seen = stale                                        # holds seq 0: its advance must change nothing
        await first.advance_to_head()
        assert (await row()).head_seq == 4, "an older view never moves the watermark backwards"

        async with session.SessionLocal() as db:                  # an unrelated hash at the same sequence
            await db.execute(update(DeploymentLedger).values(head_hash="0" * 64))
            await db.commit()
        checker = LedgerGuard()
        with pytest.raises(LedgerRefused) as refused:
            await checker.startup()
        assert refused.value.reason == "ledger_diverged"
        for each in [first, checker, *guards]:
            each.reset()

    on_postgres(scenario)


def test_startup_refuses_an_older_copy_of_the_ledger(on_postgres, ledger, tmp_path):
    async def scenario(engine):
        await ledger_admin.initialise("smoke-deployment", str(ledger), require_mount=False)
        older = tmp_path / "older-copy.log"
        shutil.copy2(ledger, older)
        guard = LedgerGuard()
        await guard.startup()
        for _ in range(2):
            Ledger(str(ledger)).append_sync("intent", str(uuid4()), "supabase:smoke", utcnow())
            await guard.appended()                                # reads the new line and moves the watermark
        assert (await row()).head_seq == 2
        shutil.copy2(older, ledger)                               # the volume restored from an older backup
        guard.reset()
        with pytest.raises(LedgerRefused) as refused:
            await LedgerGuard().startup()
        assert refused.value.reason == "ledger_truncated", "the copy ends before the line the database recorded"
        assert (await load_binding()).head_seq == 2, "the refusal changes nothing"

    on_postgres(scenario)
