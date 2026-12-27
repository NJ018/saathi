"""The deletion ledger's protection in a running backend (app.services.ledger_guard, app.services.ledger_admin):
what makes a deployment protected, every way startup refuses, settings that can't switch the protection off,
failures noticed while serving (and the gate that then stops private requests), a watermark that only moves
forward along the chain, and the operator workflows. Synthetic accounts, temporary files and databases only."""
import asyncio
import os
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from app.config import settings
from app.db import fence, session
from app.db.models import AccountDeletion, DeploymentLedger, utcnow
from app.services import account_deletion as deletion
from app.services import deletion_ledger, ledger_admin
from app.services.deletion_ledger import Ledger, chain, line_text, parse
from app.services.ledger_guard import LedgerRefused, guard
from tests.deletion_helpers import enable_deletion


def run(client, function, *args, **kwargs):
    async def call():
        return await function(*args, **kwargs)
    return client.portal.call(call)


def in_db(client, work):
    async def call():
        with fence.lifted():
            async with session.SessionLocal() as db:
                result = await work(db)
                await db.commit()
                return result
    return client.portal.call(call)


def binding_row(client):
    return in_db(client, lambda db: db.get(DeploymentLedger, 1))


def ledger_path(tmp_path):
    return tmp_path / "ledger" / "deletions.log"


def started(local_client):
    """Start once, so the test ledger is initialised and bound, and stop again."""
    with local_client():
        assert guard.verified


def refuses(local_client, reason):
    with pytest.raises(LedgerRefused) as refused:
        with local_client():
            pass
    assert refused.value.reason == reason, refused.value
    return refused.value


def add_events(client, count=3):
    """Real deletion-ledger events through the service, each advancing the watermark."""
    book = deletion.ledger()
    for _ in range(count):
        run(client, deletion.record, book, "intent", str(uuid4()), f"supabase:{uuid4()}", utcnow())


# --- What is protected --------------------------------------------------------------------------------------

def test_an_unprotected_development_backend_runs_without_a_ledger(local_client):
    with local_client() as client:
        assert guard.state == "unprotected"
        assert client.get("/health/ready").json() == {"status": "ready"}
        assert "ledger_not_bound" in deletion.availability().reasons


def test_staging_production_and_deletion_records_each_make_a_deployment_protected(local_client, monkeypatch):
    with local_client() as client:
        for environment in ("staging", "production"):
            with monkeypatch.context() as scoped:
                scoped.setattr(settings, "saathi_environment", environment)
                with pytest.raises(LedgerRefused, match="ledger_not_initialised"):
                    run(client, guard.startup)
        guard.reset()
        now = utcnow()
        in_db(client, lambda db: _add(db, AccountDeletion(user_id="supabase:x", deletion_id=str(uuid4()),
                                                            status_token_hash="d" * 64, requested_at=now,
                                                            next_run_at=now, updated_at=now)))
    refuses(local_client, "ledger_not_initialised")


async def _add(db, row):
    db.add(row)


def test_a_bound_database_cant_skip_its_ledger_by_changing_settings(local_client, monkeypatch, tmp_path):
    enable_deletion(monkeypatch, tmp_path)
    started(local_client)
    path = ledger_path(tmp_path)
    monkeypatch.setattr(settings, "account_deletion_ledger_path", "")          # the path removed
    monkeypatch.setattr(settings, "account_deletion_backup_days", 0)           # deletion switched off
    monkeypatch.setattr(deletion, "provider", None)                            # no Supabase key
    monkeypatch.setattr(settings, "saathi_environment", "development")
    monkeypatch.setattr(settings, "account_deletion_ledger_require_mount", False)
    with local_client():
        assert guard.verified and guard.ledger.path == path, "the binding says where the ledger is"
    hidden = path.with_name("hidden.log")
    path.rename(hidden)
    refuses(local_client, "ledger_missing")
    hidden.rename(path)
    monkeypatch.setattr(settings, "account_deletion_ledger_path", str(tmp_path / "elsewhere.log"))
    refuses(local_client, "ledger_path_changed")


# --- Startup refusals ---------------------------------------------------------------------------------------

def test_startup_refuses_a_missing_volume_a_wrong_marker_bad_permissions_and_links(local_client, monkeypatch, tmp_path):
    folder = tmp_path / "ledger"
    folder.mkdir(mode=0o700)
    os.chmod(folder, 0o700)
    monkeypatch.setattr(settings, "account_deletion_ledger_path", str(folder / "deletions.log"))
    monkeypatch.setattr(deletion_ledger.os.path, "ismount", lambda path: str(path) == str(folder))
    with local_client() as client:
        run(client, ledger_admin.initialise, "mounted", require_mount=True)
        assert binding_row(client).requires_mount is True
    monkeypatch.setattr(deletion_ledger.os.path, "ismount", lambda path: False)        # the volume isn't there
    refuses(local_client, "volume_not_mounted")
    monkeypatch.setattr(deletion_ledger.os.path, "ismount", lambda path: str(path) == str(folder))
    with local_client():
        assert guard.verified
    marker = Ledger(folder / "deletions.log").marker_path
    original = marker.read_text()
    marker.write_text(line_text({"type": "marker", "ledger": str(uuid4()), "deployment": "other", "created": "x"}) + "\n")
    refuses(local_client, "marker_mismatch")
    marker.write_text(original)
    (folder / "deletions.log").chmod(0o644)
    refuses(local_client, "ledger_permissions")
    (folder / "deletions.log").chmod(0o600)
    folder.chmod(0o770)
    refuses(local_client, "ledger_permissions")
    folder.chmod(0o700)
    with local_client():
        assert guard.verified


def test_startup_refuses_an_older_copy_another_deployments_ledger_and_a_diverged_line(local_client, monkeypatch, tmp_path):
    enable_deletion(monkeypatch, tmp_path)
    path = ledger_path(tmp_path)
    with local_client() as client:
        add_events(client, 1)
        older = path.read_bytes()
        add_events(client, 2)
        assert binding_row(client).head_seq == 3
    current = path.read_bytes()
    path.write_bytes(older)
    refuses(local_client, "ledger_truncated")
    path.write_bytes(current)
    header = parse(current).header
    impostor = {**header, "ledger": str(uuid4())}
    path.write_text(line_text(impostor) + "\n")
    refuses(local_client, "ledger_wrong_deployment")
    rewritten = [{"event": "intent", "deletion": str(uuid4()), "account": "supabase:forged", "at": "2026-12-27T00:00:00+00:00"}
                 for _ in range(3)]
    anchor = (header["base"]["seq"], header["base"]["hash"])
    path.write_text(line_text(header) + "\n" + "".join(text + "\n" for text in chain(rewritten, anchor)))
    refuses(local_client, "ledger_diverged")
    path.write_bytes(current)
    with local_client():
        assert guard.verified


# --- While serving ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("damage", ["removed", "truncated", "permissions", "marker", "binding", "replaced"])
def test_a_ledger_that_fails_while_serving_stops_every_private_request(local_client, monkeypatch, tmp_path, damage):
    enable_deletion(monkeypatch, tmp_path)
    path = ledger_path(tmp_path)
    with local_client() as client:
        add_events(client, 1)
        older = path.read_bytes()
        add_events(client, 2)
        assert client.get("/auth/me").status_code == 200
        if damage == "removed":
            path.unlink()
        elif damage == "truncated":
            path.write_bytes(older)
        elif damage == "permissions":
            path.chmod(0o644)
        elif damage == "marker":
            Ledger(path).marker_path.unlink()
        elif damage == "binding":
            in_db(client, lambda db: db.execute(DeploymentLedger.__table__.delete()))
        else:
            replacement = path.with_name("replacement.log")
            replacement.write_bytes(older)
            replacement.chmod(0o600)
            os.replace(replacement, path)
        assert run(client, guard.recheck) is False and guard.failed
        assert client.get("/auth/me").status_code == 503
        assert client.get("/account/deletion").status_code == 503
        assert client.get("/health/live").status_code == 200
        ready = client.get("/health/ready")
        assert ready.status_code == 503 and ready.json() == {"status": "not_ready", "failing": ["ledger"]}
        assert "path" not in ready.text and str(tmp_path) not in ready.text


def test_rechecks_read_only_what_was_appended(local_client, monkeypatch, tmp_path):
    enable_deletion(monkeypatch, tmp_path)
    with local_client() as client:
        add_events(client, 2)
        reads = []
        real_parse = deletion_ledger.parse
        monkeypatch.setattr("app.services.ledger_guard.parse", lambda data: reads.append(len(data)) or real_parse(data))
        add_events(client, 1)
        assert run(client, guard.recheck) and reads == [], "an append is checked incrementally, not re-parsed whole"


# --- The watermark ------------------------------------------------------------------------------------------

def test_the_watermark_only_moves_forward_along_the_chain(local_client, monkeypatch, tmp_path):
    import copy
    enable_deletion(monkeypatch, tmp_path)
    path = ledger_path(tmp_path)
    with local_client() as client:
        add_events(client, 3)
        row = binding_row(client)
        assert row.head_seq == 3 and row.head_hash == guard.seen.head[1]
        stale = in_db(client, lambda db: db.execute(update(DeploymentLedger).where(
            DeploymentLedger.id == 1, DeploymentLedger.head_seq == 1).values(head_seq=0)))
        assert stale.rowcount == 0, "a writer holding an older watermark changes nothing"
        older_view = copy.deepcopy(guard.seen)
        add_events(client, 2)
        current_view, guard.seen = guard.seen, older_view
        run(client, guard.advance_to_head)
        assert binding_row(client).head_seq == 5, "a process with an older view never moves it backwards"
        guard.seen = current_view

        for _ in range(3):                  # durable appends the watermark hasn't followed yet
            Ledger(path).append_sync("intent", str(uuid4()), "supabase:late", utcnow())
        assert run(client, guard.recheck) and binding_row(client).head_seq == 5

        async def many():
            await asyncio.gather(*(guard.advance_to_head() for _ in range(8)))
        client.portal.call(many)
        assert binding_row(client).head_seq == 8 and guard.verified, "concurrent advances settle on the head"
        in_db(client, lambda db: db.execute(update(DeploymentLedger).values(head_hash="0" * 64)))
        assert run(client, guard.recheck) is False and guard.reason == "ledger_diverged", \
            "an unrelated hash at the same sequence is never valid"


def test_a_database_restored_under_a_running_backend_stops_it(local_client, monkeypatch, tmp_path):
    """Its watermark goes back to an older line, still on the chain: only a restore (or a hand edit) does that."""
    enable_deletion(monkeypatch, tmp_path)
    with local_client() as client:
        add_events(client, 3)
        older = guard.seen.hashes[1]
        in_db(client, lambda db: db.execute(update(DeploymentLedger).values(head_seq=1, head_hash=older)))
        assert run(client, guard.recheck) is False and guard.reason == "database_watermark_regressed"
        assert client.get("/auth/me").status_code == 503 and client.get("/health/live").status_code == 200


def test_a_crash_between_an_append_and_the_watermark_update_is_caught_up(local_client, monkeypatch, tmp_path):
    enable_deletion(monkeypatch, tmp_path)
    path = ledger_path(tmp_path)
    with local_client() as client:
        add_events(client, 1)
    Ledger(path).append_sync("intent", str(uuid4()), "supabase:late", utcnow())         # durable, watermark not moved
    with local_client() as client:
        assert guard.verified and binding_row(client).head_seq == 2, "behind is normal, and caught up at startup"


# --- Operator workflows -------------------------------------------------------------------------------------

def test_init_refuses_a_bound_database_unresolved_deletions_and_an_existing_ledger(local_client, monkeypatch, tmp_path):
    folder = tmp_path / "ledger"
    folder.mkdir(mode=0o700)
    os.chmod(folder, 0o700)
    monkeypatch.setattr(settings, "account_deletion_ledger_path", str(folder / "deletions.log"))
    with local_client() as client:
        now = utcnow()
        in_db(client, lambda db: _add(db, AccountDeletion(user_id="supabase:p", deletion_id=str(uuid4()),
                                                            status_token_hash="e" * 64, requested_at=now,
                                                            next_run_at=now, updated_at=now)))
        with pytest.raises(ledger_admin.AdminRefused, match="pending or quarantined") as refused:
            run(client, ledger_admin.initialise, "d")
        assert refused.value.reason == "unresolved_deletions" and not (folder / "deletions.log").exists()
        in_db(client, lambda db: db.execute(AccountDeletion.__table__.delete()))
        run(client, ledger_admin.initialise, "d")
        before = (folder / "deletions.log").read_bytes()
        with pytest.raises(ledger_admin.AdminRefused) as bound:
            run(client, ledger_admin.initialise, "again")
        assert bound.value.reason == "already_bound"
        in_db(client, lambda db: db.execute(DeploymentLedger.__table__.delete()))
        with pytest.raises(ledger_admin.AdminRefused) as exists:
            run(client, ledger_admin.initialise, "again")
        assert exists.value.reason == "ledger_exists" and (folder / "deletions.log").read_bytes() == before


def test_bind_never_replaces_the_identity_or_resets_the_watermark(local_client, monkeypatch, tmp_path):
    enable_deletion(monkeypatch, tmp_path)
    path = ledger_path(tmp_path)
    with local_client() as client:
        add_events(client, 2)
        with pytest.raises(ledger_admin.AdminRefused) as bound:
            run(client, ledger_admin.bind)
        assert bound.value.reason == "already_bound"
        other_folder = tmp_path / "other"
        other_folder.mkdir(mode=0o700)
        os.chmod(other_folder, 0o700)
        Ledger(other_folder / "deletions.log").init_sync("test-deployment", require_mount=False)
        with pytest.raises(ledger_admin.AdminRefused) as replaced:
            run(client, ledger_admin.bind, str(other_folder / "deletions.log"))
        assert replaced.value.reason == "marker_mismatch", "another ledger is never bound in place of this one"
        moved_folder = tmp_path / "moved"
        moved_folder.mkdir(mode=0o700)
        os.chmod(moved_folder, 0o700)
        for name in ("deletions.log", ".saathi-ledger"):
            (moved_folder / name).write_bytes((path.parent / name).read_bytes())
            (moved_folder / name).chmod(0o600)
        row = binding_row(client)
        moved = run(client, ledger_admin.bind, str(moved_folder / "deletions.log"))
        assert moved.ledger_id == row.ledger_id and (moved.head_seq, moved.head_hash) == (row.head_seq, row.head_hash)
        assert binding_row(client).ledger_path == str(moved_folder / "deletions.log")


def test_bind_after_a_restore_from_before_init_needs_reconcile_first(local_client, monkeypatch, tmp_path):
    enable_deletion(monkeypatch, tmp_path)
    path = ledger_path(tmp_path)
    with local_client() as client:
        run(client, deletion.record, deletion.ledger(), "accepted", str(uuid4()), "supabase:gone", utcnow(), "c" * 64)
        in_db(client, lambda db: db.execute(DeploymentLedger.__table__.delete()))       # "restored" from before init
        with pytest.raises(ledger_admin.AdminRefused) as behind:
            run(client, ledger_admin.bind, str(path))
        assert behind.value.reason == "database_behind_ledger"


def test_check_only_reads(local_client, monkeypatch, tmp_path):
    enable_deletion(monkeypatch, tmp_path)
    folder = ledger_path(tmp_path).parent
    with local_client() as client:
        add_events(client, 2)

        def snapshot():
            return {name: (folder / name).stat().st_mtime_ns for name in sorted(os.listdir(folder))}
        before, row = snapshot(), binding_row(client)
        report = run(client, ledger_admin.check)
        assert report.ok and dict(report.checks)["watermark"] == "ok" and report.head == 2
        assert snapshot() == before and binding_row(client).updated_at == row.updated_at
        (folder / "deletions.log").write_bytes((folder / "deletions.log").read_bytes()[:-5])
        damaged = snapshot()
        report = run(client, ledger_admin.check)
        assert not report.ok and dict(report.checks)["watermark"] == "ledger_truncated"
        assert snapshot() == damaged, "a damaged ledger is reported, never repaired"


def test_adopt_binds_a_converted_v1_ledger_that_startup_then_verifies(local_client, monkeypatch, tmp_path):
    from tests.test_deletion_ledger import v1_line
    folder = tmp_path / "ledger"
    folder.mkdir(mode=0o700)
    os.chmod(folder, 0o700)
    path = folder / "deletions.log"
    path.write_text(v1_line("intent", str(uuid4()), "supabase:open", utcnow()))
    path.chmod(0o600)
    monkeypatch.setattr(settings, "account_deletion_ledger_path", str(path))
    with local_client() as client:
        binding, backup = run(client, ledger_admin.adopt, "adopted")
        assert binding.head_seq == 1 and backup.exists()
    with local_client():
        assert guard.verified and [e.state for e in guard.ledger.entries_sync().values()] == ["intent"]


def test_the_operator_cli_reports_codes_only(local_client, monkeypatch, tmp_path, capsys):
    from app import accounts
    enable_deletion(monkeypatch, tmp_path)
    started(local_client)
    assert asyncio.run(accounts.main(["ledger", "check"])) == 0
    output = capsys.readouterr().out
    assert "watermark: ok" in output and "@" not in output
    assert asyncio.run(accounts.main(["ledger", "init", "--deployment", "x"])) == 1, "needs --backend-stopped"
    ledger_path(tmp_path).unlink()
    assert asyncio.run(accounts.main(["ledger", "check"])) == 1
    assert "place: ledger_missing" in capsys.readouterr().out
