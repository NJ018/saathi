"""Restoring a database backup after account deletions (docs/SETTINGS_PRIVACY.md#restoring-a-backup), on
disposable SQLite files and a synthetic ledger: the restored database forgets a deletion, brings back its rows,
checkpoints and sessions, and Supabase brings back its identity; `python -m app.accounts reconcile` finds and
redoes it, quarantines what it can't settle, and says when the backend may start again."""
import asyncio
import sqlite3
from contextlib import closing
from pathlib import Path
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app import accounts
from app.api import auth
from app.config import settings
from app.db import session
from app.db.models import AccountDeletion, AuthSession, DeploymentLedger, utcnow
from app.graph import checkpoint_store as store
from app.graph.fenced_saver import open_saver
from app.repositories import account_deletion as repository
from app.services.deletion_ledger import Ledger
from tests.deletion_helpers import enable_deletion, grant, identity, seed, status_token, supabase_account


def copy_database(source, target):
    """SQLite's online backup: a consistent copy, write-ahead log included."""
    with closing(sqlite3.connect(source)) as origin, closing(sqlite3.connect(target)) as copy:
        origin.backup(copy)


def back_up(tmp_path, name):
    for file in ("app.db", "checkpoints.db"):
        copy_database(tmp_path / file, tmp_path / f"{name}-{file}")


def restore(tmp_path, name):
    for file in ("app.db", "checkpoints.db"):
        copy_database(tmp_path / f"{name}-{file}", tmp_path / file)


def query(work):
    async def call():
        try:
            async with session.SessionLocal() as db:
                return await work(db)
        finally:
            await session.engine.dispose()
    return asyncio.run(call())


def checkpoint_rows(prefix):
    async def count():
        async with open_saver(settings.database_url, settings.checkpoint_path) as saver:
            return await store.count_prefix(saver, prefix)
    return asyncio.run(count())


def command(*argv):
    return asyncio.run(accounts.main(list(argv)))


@pytest.fixture
def world(local_client, sign_in_test_account, fake_models, monkeypatch, tmp_path):
    """Three synthetic accounts with data everywhere; a backup; then one account deleted completely, and an
    intent written for another whose database transaction never answered."""
    provider = enable_deletion(monkeypatch, tmp_path)
    gone, kept, doubtful = supabase_account(), supabase_account(), supabase_account()
    provider.identities |= {identity(gone), identity(kept), identity(doubtful)}
    with local_client(user_id=None) as client:
        for user_id in (gone, kept, doubtful):
            client.cookies.clear()
            sign_in_test_account(client, user_id)
            assert client.post("/chat", json={"persona": "friend", "message": "Hello", "conversation_id": "c1"}).status_code == 200

            async def rows(user_id=user_id):
                async with session.SessionLocal() as db:
                    await seed(db, user_id)
            client.portal.call(rows)
        back_up(tmp_path, "nightly")

        client.cookies.clear()
        sign_in_test_account(client, gone)

        async def confirm():
            async with session.SessionLocal() as db:
                digest = __import__("hashlib").sha256(client.cookies[auth.cookie_name()].encode()).hexdigest()
                await grant(db, digest, gone)
        client.portal.call(confirm)
        token = status_token()
        assert client.post("/account/deletion", json={"confirmation": "delete my account",
                                                      "status_token": token}).status_code == 202
        client.portal.call(client.app.state.deletion_worker.tick)
        Ledger(settings.account_deletion_ledger_path).append_sync("intent", str(uuid4()), doubtful,
                                                                  utcnow() - timedelta(hours=1), "9" * 64)
    assert identity(gone) not in provider.identities
    return {"gone": gone, "kept": kept, "doubtful": doubtful, "token": token, "provider": provider,
            "tmp": tmp_path, "client": local_client}


def markers():
    return query(lambda db: repository.all_markers(db))


def left(user_id):
    return query(lambda db: repository.remaining(db, user_id))


def test_reconcile_redoes_a_deletion_the_restore_forgot_and_quarantines_what_it_cant_prove(world):
    gone, kept, doubtful, provider = world["gone"], world["kept"], world["doubtful"], world["provider"]
    restore(world["tmp"], "nightly")
    provider.identities.add(identity(gone))          # Supabase restored to the same night
    assert markers() == [] and left(gone) and checkpoint_rows(f"{gone}:")
    kept_rows = left(kept)

    assert command("reconcile") == 1, "refused until the operator says the backend is stopped"
    assert markers() == []

    assert command("reconcile", "--backend-stopped") == 2
    by_account = {row.user_id: row for row in markers()}
    assert by_account[gone].status == "completed" and by_account[gone].provider_status == "deleted"
    assert left(gone) == {} and checkpoint_rows(f"{gone}:") == 0
    assert identity(gone) not in provider.identities and identity(kept) in provider.identities
    assert by_account[doubtful].status == "quarantined", "an unsettled intent fences the account, nothing more"
    assert left(doubtful), "and deletes none of it"
    assert identity(doubtful) in provider.identities
    assert query(lambda db: db.scalar(select(AuthSession.token_hash))) is None, "every restored session revoked"
    assert {table: count for table, count in left(kept).items() if table != "auth_sessions"} == \
        {table: count for table, count in kept_rows.items() if table != "auth_sessions"}
    assert checkpoint_rows(f"{kept}:")

    with world["client"](user_id=None) as client:
        status = client.get("/account/deletion/status", headers={"X-Saathi-Deletion-Token": world["token"]})
        assert status.json()["state"] == "completed", "the status link from before the restore still answers"

    assert command("release", by_account[doubtful].deletion_id) == 0
    assert all(row.user_id != doubtful for row in markers())
    entry = Ledger(settings.account_deletion_ledger_path).entries_sync()[by_account[doubtful].deletion_id]
    assert entry.state == "aborted" and left(doubtful)
    assert command("reconcile", "--backend-stopped") == 0, "nothing left to settle"


def test_the_backend_wont_start_on_a_restored_database_until_it_is_reconciled(world, capsys):
    gone = world["gone"]
    restore(world["tmp"], "nightly")
    with pytest.raises(RuntimeError, match="1 account deletion.*reconcile --backend-stopped"):
        with world["client"](user_id=None):
            pass
    assert left(gone), "nothing served, nothing changed"
    assert command("status") == 0
    output = capsys.readouterr().out
    assert "missing from the database: 1" in output and "open intents: 1" in output
    assert command("reconcile", "--backend-stopped") == 2
    with world["client"](user_id=None) as client:
        assert client.get("/health").status_code == 200


def test_an_open_intent_outside_a_restore_is_released_by_an_operator(world, capsys):
    doubtful = world["doubtful"]
    [entry] = [e for e in Ledger(settings.account_deletion_ledger_path).entries_sync().values() if e.account_id == doubtful]
    assert command("quarantined") == 0
    assert f"{entry.deletion_id} " in capsys.readouterr().out
    assert command("confirm", entry.deletion_id) == 1, "only reconciling a restore can quarantine it for confirming"
    assert command("release", entry.deletion_id) == 0
    assert Ledger(settings.account_deletion_ledger_path).entries_sync()[entry.deletion_id].state == "aborted"
    assert command("release", entry.deletion_id) == 1
    assert left(doubtful), "releasing deletes nothing"


def test_a_quarantined_deletion_confirmed_by_the_operator_goes_ahead(world):
    doubtful = world["doubtful"]
    restore(world["tmp"], "nightly")
    assert command("reconcile", "--backend-stopped") == 2
    quarantined = next(row for row in markers() if row.user_id == doubtful)
    assert command("confirm", quarantined.deletion_id) == 0
    assert command("confirm", quarantined.deletion_id) == 1, "only a quarantined deletion can be confirmed"
    assert command("reconcile", "--backend-stopped") == 0
    row = next(row for row in markers() if row.user_id == doubtful)
    assert row.status == "completed" and left(doubtful) == {} and checkpoint_rows(f"{doubtful}:") == 0


def test_another_copy_of_the_ledger_fills_in_what_the_primary_lost(world, tmp_path):
    gone = world["gone"]
    primary = Ledger(settings.account_deletion_ledger_path)
    copy = tmp_path / "ledger" / "offsite-copy.log"
    copy.write_bytes(primary.path.read_bytes())
    copy.chmod(0o600)
    as_that_night = primary.path.read_text().splitlines(keepends=True)[0]      # the header, before any deletion
    restore(world["tmp"], "nightly")
    primary.path.write_text("")                       # replaced by an empty file: refused, nothing changes
    assert command("reconcile", "--backend-stopped") == 1
    assert left(gone) and query(lambda db: db.scalar(select(AuthSession.token_hash))) is not None
    primary.path.write_text(as_that_night)            # restored to the same night as the database
    assert command("reconcile", "--backend-stopped") == 0, "the two agree: nothing can tell the deletion was lost"
    assert left(gone), "without the copy the deletion can't be found"
    assert command("reconcile", "--backend-stopped", "--ledger", str(copy)) == 2
    assert left(gone) == {} and any(row.user_id == gone and row.status == "completed" for row in markers())
    assert {entry.state for entry in primary.entries_sync().values()} >= {"completed"}, "written back to the primary"


def test_a_deletion_only_the_database_remembers_is_written_to_the_ledger_before_it_runs_again(world):
    """The ledger lost a deletion the database still has (an older copy of the ledger was put back): it is
    recorded first and runs again from `accept`, so nothing is erased while only the database knows it."""
    gone = world["gone"]
    primary = Ledger(settings.account_deletion_ledger_path)
    deletion_id = next(row.deletion_id for row in markers() if row.user_id == gone)
    # Compaction as the worker would run it, but sooner: never past the database's watermark, so the ledger still
    # verifies, and the database remembers a deletion the ledger no longer holds.
    watermark = query(lambda db: db.scalar(select(DeploymentLedger.head_seq)))
    assert primary.compact_sync(lambda entry: entry.deletion_id != deletion_id, watermark_seq=watermark,
                                older_than=utcnow() + timedelta(days=1)) >= 1
    assert deletion_id not in primary.entries_sync()
    assert command("reconcile", "--backend-stopped", "--no-run") == 2
    row = next(row for row in markers() if row.deletion_id == deletion_id)
    assert row.status == "pending" and row.stage == "accept", "from the start: the ledger before any erasing"
    assert primary.entries_sync()[deletion_id].state == "accepted"
    assert command("reconcile", "--backend-stopped") == 2
    assert next(row for row in markers() if row.deletion_id == deletion_id).status == "completed"
    assert primary.entries_sync()[deletion_id].state == "completed" and left(gone) == {}


def test_reconcile_stops_before_changing_anything_when_the_ledger_cant_be_used(world, monkeypatch):
    restore(world["tmp"], "nightly")
    Ledger(settings.account_deletion_ledger_path).path.chmod(0o644)
    assert command("reconcile", "--backend-stopped") == 1
    assert markers() == [] and query(lambda db: db.scalar(select(AuthSession.token_hash))) is not None
    path = Path(settings.account_deletion_ledger_path)
    monkeypatch.setattr(settings, "account_deletion_ledger_path", "")
    assert command("reconcile", "--backend-stopped") == 1, "the binding still names the ledger: no way around its checks"
    path.chmod(0o600)
    assert command("reconcile", "--backend-stopped") == 2, "and finds it without the setting"


def test_an_incomplete_deletion_keeps_the_backend_closed(world):
    gone, provider = world["gone"], world["provider"]
    restore(world["tmp"], "nightly")
    provider.identities.add(identity(gone))
    provider.failures = ["provider_timeout"] * 40
    assert command("reconcile", "--backend-stopped") == 3
    row = next(row for row in markers() if row.user_id == gone)
    assert row.status == "pending" and row.stage == "provider"
    assert left(gone) == {}, "the restored rows are gone again even while Supabase isn't answering"
    provider.failures = []
    assert command("reconcile", "--backend-stopped") == 2


def test_status_reports_counts_only(world, capsys):
    assert command("status") == 0
    output = capsys.readouterr().out
    assert output.splitlines()[0] == "available" and "completed/done: 1" in output
    assert world["gone"] not in output and "@" not in output
