"""Account deletion (docs/SETTINGS_PRIVACY.md#account-deletion): availability, the request, the fence, the
worker's stages and leases, the ledger's failure orderings, the identity provider, and two synthetic accounts
in every feature, one deleted and one kept. Supabase is a double or a mocked transport; nothing goes out."""
import asyncio
import json
import logging
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

import httpx
from pydantic import SecretStr
import pytest
from fastapi import Request
from sqlalchemy import delete, select, text, update

from app.api import auth, chat
from app.config import settings
from app.core.limits import limiter
from app.db import fence, session
from app.db.models import AccountDeletion, AuthSession, ProviderUsage, User, utcnow
from app.graph import checkpoint_store as store
from app.repositories import account_deletion as repository
from app.services import account_deletion as deletion
from app.services import deletion_ledger, supabase_admin, usage
from app.services.deletion_ledger import Ledger
from app.services.ledger_guard import LedgerRefused, guard
from tests.deletion_helpers import (FakeProvider, bind_ledger_now, enable_deletion, grant, identity, remaining, seed, status_token,
                                    supabase_account, table_counts, totals)

CONFIRM = "delete my account"


# --- Helpers -------------------------------------------------------------------------------------------------

def run(client, function, *args):
    return client.portal.call(function, *args)


def in_db(client, work):
    async def call():
        async with session.SessionLocal() as db:
            result = await work(db)
            await db.commit()
            return result
    return run(client, call)


def session_hash(client) -> str:
    return sha256(client.cookies[auth.cookie_name()].encode()).hexdigest()


def sign_in_as(client, sign_in_test_account, user_id) -> str:
    client.cookies.clear()
    sign_in_test_account(client, user_id)
    return client.cookies[auth.cookie_name()]


def use(client, cookie):
    client.cookies.clear()
    client.cookies.set(auth.cookie_name(), cookie)


def confirm(client, user_id):
    digest = session_hash(client)
    in_db(client, lambda db: grant(db, digest, user_id))


def ask(client, token=None, confirmation=CONFIRM):
    token = token or status_token()
    return client.post("/account/deletion", json={"confirmation": confirmation, "status_token": token}), token


def tick(client, times=1):
    for _ in range(times):
        run(client, client.app.state.deletion_worker.tick)


def marker(client, user_id) -> AccountDeletion | None:
    return in_db(client, lambda db: repository.get(db, user_id))


def set_marker(client, user_id=None, **values):
    async def write(db):
        with fence.lifted():
            statement = update(AccountDeletion).values(**values)
            if user_id is not None:
                statement = statement.where(AccountDeletion.user_id == user_id)
            await db.execute(statement)
    in_db(client, write)


def due_now(client, user_id):
    """Skip the backoff wait, as time passing would."""
    set_marker(client, user_id, next_run_at=utcnow() - timedelta(seconds=1))


def ledger_events(deletion_id=None):
    records = Ledger(settings.account_deletion_ledger_path).records_sync()
    return [record["event"] for record in records if deletion_id is None or record["deletion"] == deletion_id]


def status_of(client, token):
    client.cookies.clear()
    return client.get("/account/deletion/status", headers={"X-Saathi-Deletion-Token": token})


def chat_turn(client, conversation="c1", persona="friend", message="Hello there"):
    response = client.post("/chat", json={"persona": persona, "message": message, "conversation_id": conversation,
                                          "turn_id": f"t-{uuid4().hex[:12]}"})
    assert response.status_code == 200, response.text
    return response.json()


def checkpoints(client, prefix):
    return run(client, store.count_prefix, client.app.state.saver, prefix)


@pytest.fixture
def deleting(monkeypatch, tmp_path):
    """A server that can delete accounts, with a Supabase double that knows the accounts it is given."""
    provider = enable_deletion(monkeypatch, tmp_path)
    return provider


# --- Availability --------------------------------------------------------------------------------------------

def test_unavailable_until_the_provider_ledger_and_backup_horizon_are_all_configured(local_client, monkeypatch, tmp_path):
    with local_client() as client:
        assert client.get("/account/deletion").json() == {"available": False, "confirmation": CONFIRM}
        assert "ledger_not_bound" in deletion.availability().reasons
        refused, _ = ask(client)
        assert refused.status_code == 503 and refused.json()["code"] == "deletion_unavailable"
        assert client.get("/auth/me").status_code == 200, "nothing changed: still signed in"
        assert marker(client, "integration-user") is None

        provider = enable_deletion(monkeypatch, tmp_path)
        bind_ledger_now(client)
        assert client.get("/account/deletion").json()["available"] is True
        with monkeypatch.context() as scoped:
            scoped.setattr(settings, "account_deletion_backup_days", 0)
            assert deletion.availability().reasons == ("backup_horizon_not_confirmed",)
            assert client.get("/account/deletion").json()["available"] is False
        with monkeypatch.context() as scoped:
            scoped.setattr(settings, "account_deletion_ledger_path", "")
            assert deletion.availability().available, "the binding names the ledger: the setting can't switch it off"
        provider.ready = False
        assert deletion.availability().reasons == ("provider_not_configured",)


def test_the_ledger_must_be_private_to_the_backend(local_client, monkeypatch, tmp_path):
    """A change of permissions while serving fails the guard: deletion stops, and so does every private request."""
    enable_deletion(monkeypatch, tmp_path)
    folder = tmp_path / "ledger"
    path = folder / "deletions.log"
    for change, undo, label in ((lambda: path.chmod(0o644), lambda: path.chmod(0o600), "readable by others"),
                                (lambda: folder.chmod(0o777), lambda: folder.chmod(0o700), "a folder anyone can write to")):
        with local_client() as client:
            assert deletion.availability().available
            change()
            assert run(client, guard.recheck) is False
            assert deletion.availability().reasons == ("ledger_unavailable",), label
            assert client.get("/auth/me").status_code == 503, label
            assert client.get("/health/live").status_code == 200
            undo()
    elsewhere = tmp_path / "elsewhere.log"
    path.rename(elsewhere)
    path.symlink_to(elsewhere)
    with pytest.raises(LedgerRefused, match="ledger_permissions"):
        with local_client():
            pass


def test_no_setting_lets_production_skip_the_identity_stage(local_client, monkeypatch, tmp_path):
    """Localhost origins and insecure cookies, as a development server has, don't stand in for Supabase."""
    enable_deletion(monkeypatch, tmp_path)
    with local_client():
        monkeypatch.setattr(deletion, "provider", None)                 # the real admin client
        monkeypatch.setattr(settings, "auth_cookie_secure", False)
        monkeypatch.setattr(settings, "cors_origins", ["http://localhost:5173", "http://127.0.0.1:5173"])
        monkeypatch.setattr(settings, "supabase_url", "http://localhost:54321")
        monkeypatch.setattr(settings, "supabase_secret_key", SecretStr("development-key"))
        assert deletion.availability().reasons == ("provider_not_configured",), "only HTTPS Supabase counts"
        monkeypatch.setattr(settings, "supabase_url", "https://project.example.test")
        monkeypatch.setattr(settings, "supabase_secret_key", SecretStr(""))
        assert deletion.availability().reasons == ("provider_not_configured",), "and only with the secret key"
    for name in ("ACCOUNT_DELETION_PROVIDER", "account_deletion_provider", "deletion_provider"):
        assert not hasattr(settings, name.lower()), "no configuration can replace the provider"


# --- The whole lifecycle -------------------------------------------------------------------------------------

def test_deleting_one_account_erases_everything_it_owns_and_nothing_of_the_other(
        local_client, sign_in_test_account, fake_models, deleting, caplog):
    mine, theirs = supabase_account(), supabase_account()
    deleting.identities |= {identity(mine), identity(theirs)}
    caplog.set_level(logging.INFO)
    with local_client(user_id=None) as client:
        their_cookie = sign_in_as(client, sign_in_test_account, theirs)
        chat_turn(client, "kept-1")
        my_cookie = sign_in_as(client, sign_in_test_account, mine)
        chat_turn(client, "gone-1")
        chat_turn(client, "gone-2", persona="papa")
        in_db(client, lambda db: seed(db, mine))
        in_db(client, lambda db: seed(db, theirs))
        assert checkpoints(client, f"{mine}:") and checkpoints(client, f"{theirs}:")
        before_theirs = in_db(client, lambda db: remaining(db, theirs))
        global_before = in_db(client, totals)
        assert set(in_db(client, lambda db: remaining(db, mine))) == {
            table for table, _, _ in repository.plan(mine)}, "the deleted account has rows in every table"

        confirm(client, mine)
        started, token = ask(client)
        assert started.status_code == 202, started.text
        assert started.json() == {"state": "in_progress", "step": "received", "replayed": False,
                                  "requested_at": started.json()["requested_at"], "completed_at": None,
                                  "available_until": None}
        assert auth.cookie_name() in started.headers.get("set-cookie", "") and "Max-Age=0" in started.headers["set-cookie"]
        use(client, my_cookie)
        assert client.get("/auth/me").status_code == 401, "every session of the account has ended"
        row = marker(client, mine)
        assert row.status == "pending" and row.stage == "accept" and row.status_token_hash != token
        assert row.status_token_hash == sha256(deletion.base64.urlsafe_b64decode(token + "=")).hexdigest()
        assert ledger_events(row.deletion_id) == ["intent", "accepted"]

        tick(client)
        row = marker(client, mine)
        assert row.status == "completed" and row.stage == "done" and row.provider_status == "deleted"
        assert in_db(client, lambda db: remaining(db, mine)) == {}
        assert checkpoints(client, f"{mine}:") == 0
        assert deleting.calls == [("find", identity(mine)), ("delete", identity(mine)), ("find", identity(mine))]
        assert identity(theirs) in deleting.identities and identity(mine) not in deleting.identities
        assert ledger_events(row.deletion_id) == ["intent", "accepted", "completed"]

        # The other account: untouched, still signed in, its conversation intact.
        assert in_db(client, lambda db: remaining(db, theirs)) == before_theirs
        assert in_db(client, totals) == global_before, "totals across accounts don't change"
        use(client, their_cookie)
        assert client.get("/auth/me").json()["id"] == theirs
        assert checkpoints(client, f"{theirs}:") > 0

        done = status_of(client, token)
        assert done.status_code == 200 and done.headers["cache-control"] == "no-store"
        assert set(done.json()) == {"state", "step", "requested_at", "completed_at", "available_until", "replayed"}
        assert done.json()["state"] == "completed" and done.json()["available_until"]
    logged = "\n".join(record.getMessage() + json.dumps(getattr(record, "event_fields", {}), default=str)
                       for record in caplog.records)
    assert token not in logged and "synthetic" not in logged and mine not in logged


def test_the_typed_confirmation_and_a_fresh_single_use_code_are_both_needed(local_client, deleting, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_account_deletion", "20/hour")
    with local_client() as client:
        refused, _ = ask(client)
        assert refused.status_code == 403 and refused.json()["code"] == "recent_auth_required"
        assert refused.json()["purpose"] == "delete_account"
        assert ledger_events() == [], "an unconfirmed request writes nothing, not even an intent"
        in_db(client, lambda db: grant(db, session_hash(client), "integration-user", "export"))
        assert ask(client)[0].status_code == 403, "a confirmation for another purpose doesn't count"
        confirm(client, "integration-user")
        for typed in ("delete", "DELETE MY ACCOUNT!", ""):
            wrong, _ = ask(client, confirmation=typed)
            assert wrong.status_code == 422 and marker(client, "integration-user") is None
        assert client.post("/account/deletion", json={"confirmation": CONFIRM, "status_token": "short"}).status_code == 422
        started, _ = ask(client, confirmation="  Delete   my ACCOUNT ")
        assert started.status_code == 202
        consumed = in_db(client, lambda db: db.scalar(select(AuthSession.recent_auth_purpose)))
        assert consumed is None, "the account has no sessions left at all"


def test_a_lost_response_is_answered_by_the_status_token_without_signing_in(local_client, deleting):
    with local_client() as client:
        confirm(client, "integration-user")
        hash_before = session_hash(client)
        cookie = client.cookies[auth.cookie_name()]
        started, token = ask(client)
        assert started.status_code == 202
        # The browser never saw the answer: it asks again with its saved token, but has no session any more.
        use(client, cookie)
        again, _ = ask(client, token)
        assert again.status_code == 401
        pending = status_of(client, token)
        assert pending.status_code == 200 and pending.json()["state"] == "in_progress"
        # The same request reaching the service twice is answered once, from the stored hash.
        replayed = run(client, deletion.start, "integration-user", hash_before, CONFIRM, token)
        assert replayed.replayed and replayed.status.state == "in_progress"
        with pytest.raises(deletion.DeletionStarted):
            run(client, deletion.start, "integration-user", hash_before, CONFIRM, status_token())


def test_status_tokens_are_hashed_minimal_uncached_rate_limited_and_never_logged(local_client, deleting, monkeypatch,
                                                                                caplog):
    caplog.set_level(logging.DEBUG)
    with local_client() as client:
        confirm(client, "integration-user")
        _, token = ask(client)
        stored = in_db(client, lambda db: db.scalar(text("SELECT status_token_hash FROM account_deletions")))
        assert stored != token and len(stored) == 64
        for bad in ("", "x" * 43, status_token(), token[:-1] + ("A" if token[-1] != "A" else "B")):
            unknown = status_of(client, bad)
            assert unknown.status_code in (404, 422), bad
        unknown = status_of(client, status_token())
        assert unknown.status_code == 404 and unknown.json()["code"] == "not_found"
        assert "account" not in unknown.json() and "integration-user" not in unknown.text
        found = status_of(client, token)
        assert "integration-user" not in found.text and "@" not in found.text
        assert found.headers["cache-control"] == "no-store"
        monkeypatch.setattr(settings, "rate_limit_deletion_status", "3/hour")
        limiter.reset()
        codes = [status_of(client, token).status_code for _ in range(5)]
        assert codes[-1] == 429
    assert all(token not in record.getMessage() and token not in json.dumps(getattr(record, "event_fields", {}))
               for record in caplog.records)


def test_concurrent_deletion_requests_accept_exactly_one(local_client, deleting):
    with local_client() as client:
        confirm(client, "integration-user")
        digest = session_hash(client)
        tokens = [status_token() for _ in range(4)]

        async def all_at_once():
            return await asyncio.gather(*(deletion.start("integration-user", digest, CONFIRM, token) for token in tokens),
                                        return_exceptions=True)
        results = run(client, all_at_once)
        accepted = [result for result in results if isinstance(result, deletion.Started)]
        assert len(accepted) == 1 and not accepted[0].replayed, results
        # The others fail: refused as already started, or (SQLite has one writer) told the database was busy.
        assert all(isinstance(result, Exception) for result in results if result is not accepted[0]), results
        entries = Ledger(settings.account_deletion_ledger_path).entries_sync()
        assert len(entries) == len(tokens)
        assert sorted(entry.state for entry in entries.values()) == ["aborted"] * (len(tokens) - 1) + ["accepted"]
        [row] = in_db(client, lambda db: repository.all_markers(db))
        assert entries[row.deletion_id].state == "accepted"


# --- Ledger and database failures, in every order ------------------------------------------------------------

REAL_APPEND = Ledger.append_sync


def failing_ledger(monkeypatch, events):
    def append(self, event, *args, **kwargs):
        if event in events:
            raise deletion_ledger.LedgerUnavailable()
        return REAL_APPEND(self, event, *args, **kwargs)
    monkeypatch.setattr(Ledger, "append_sync", append)


def mended_ledger(monkeypatch):
    monkeypatch.setattr(Ledger, "append_sync", REAL_APPEND)


def test_ledger_failure_before_the_database_commit_changes_nothing(local_client, deleting, monkeypatch):
    with local_client() as client:
        confirm(client, "integration-user")
        failing_ledger(monkeypatch, {"intent"})
        refused, _ = ask(client)
        assert refused.status_code == 503 and refused.json()["code"] == "deletion_unavailable"
        assert marker(client, "integration-user") is None
        assert client.get("/auth/me").status_code == 200
        mended_ledger(monkeypatch)
        assert ask(client)[0].status_code == 202, "the confirmation wasn't used up by the failed attempt"


def test_ledger_failure_after_the_commit_keeps_the_fence_and_erases_nothing_until_recorded(
        local_client, deleting, monkeypatch):
    with local_client() as client:
        in_db(client, lambda db: seed(db, "integration-user"))
        confirm(client, "integration-user")
        failing_ledger(monkeypatch, {"accepted"})
        started, token = ask(client)
        assert started.status_code == 202, "accepted: the marker is the fence"
        row = marker(client, "integration-user")
        assert ledger_events(row.deletion_id) == ["intent"]
        tick(client)
        row = marker(client, "integration-user")
        assert row.stage == "accept" and row.last_error == "ledger_unavailable" and row.attempts == 1
        assert in_db(client, lambda db: remaining(db, "integration-user")), "nothing erased before the ledger knows"
        assert status_of(client, token).json()["state"] == "in_progress"
        mended_ledger(monkeypatch)
        due_now(client, "integration-user")
        tick(client)
        row = marker(client, "integration-user")
        assert row.status == "completed" and ledger_events(row.deletion_id) == ["intent", "accepted", "completed"]
        assert in_db(client, lambda db: remaining(db, "integration-user")) == {}


def test_a_corrupt_ledger_stops_the_backend_serving_and_erasing(local_client, deleting, caplog):
    """A damaged line: the ledger's integrity can't be established, so nothing acts on it. The guard fails, every
    request but the health checks is refused, readiness fails, and no deletion moves on: nothing is erased."""
    with local_client() as client:
        in_db(client, lambda db: seed(db, "integration-user"))
        confirm(client, "integration-user")
        started, token = ask(client)
        assert started.status_code == 202
        book = Ledger(settings.account_deletion_ledger_path)
        lines = book.path.read_text().splitlines(keepends=True)
        lines[1] = lines[1].replace('"intent"', '"aborted"', 1)            # its checksum no longer matches
        book.path.write_text("".join(lines))
        caplog.set_level(logging.CRITICAL)
        tick(client)
        row = marker(client, "integration-user")
        assert row.status == "pending" and row.stage == "accept" and row.attempts == 0, "the worker stopped at once"
        assert in_db(client, lambda db: remaining(db, "integration-user")), "nothing erased"
        assert guard.failed and guard.reason == "ledger_corrupt"
        assert any("deletion_ledger_refused" in record.getMessage() for record in caplog.records)
        assert client.get("/auth/me").status_code == 503 and client.get("/health/live").status_code == 200
        ready = client.get("/health/ready")
        assert ready.status_code == 503 and "ledger" in ready.json()["failing"]
        assert status_of(client, token).status_code == 503


def test_ledger_failure_at_the_end_never_reports_completion(local_client, deleting, monkeypatch):
    with local_client() as client:
        confirm(client, "integration-user")
        _, token = ask(client)
        failing_ledger(monkeypatch, {"completed"})
        tick(client)
        row = marker(client, "integration-user")
        assert row.status == "pending" and row.stage == "record" and row.last_error == "ledger_unavailable"
        shown = status_of(client, token).json()
        assert (shown["state"], shown["step"], shown["completed_at"]) == ("in_progress", "finishing", None)


def test_a_database_failure_before_commit_closes_the_intent_and_leaves_the_account_usable(
        local_client, deleting, monkeypatch):
    from app.repositories import sessions as session_repository
    with local_client() as client:
        confirm(client, "integration-user")

        async def broken(*args, **kwargs):
            raise RuntimeError("synthetic database failure")
        monkeypatch.setattr(session_repository, "revoke_all", broken)
        assert ask(client)[0].status_code == 500
        assert marker(client, "integration-user") is None
        [entry] = Ledger(settings.account_deletion_ledger_path).entries_sync().values()
        assert entry.state == "aborted", "a transaction that never committed is never treated as accepted"
        assert client.get("/auth/me").status_code == 200


def lose_the_commit_answer(monkeypatch, *, commit=True):
    """The accepting transaction's commit raises, after committing (`commit=True`, its answer lost) or
    without committing."""
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.repositories import sessions as session_repository
    original, real_revoke = AsyncSession.commit, session_repository.revoke_all

    async def commit_then_fail(self):
        flagged = self.info.pop("deletion_accept", False)
        if not flagged or commit:
            await original(self)
        if flagged:
            raise ConnectionError("synthetic lost answer")

    async def revoke_and_flag(db, user_id, keep=None):
        db.info["deletion_accept"] = True          # marks the accepting transaction
        return await real_revoke(db, user_id, keep)
    monkeypatch.setattr(AsyncSession, "commit", commit_then_fail)
    monkeypatch.setattr(session_repository, "revoke_all", revoke_and_flag)


def test_a_commit_whose_answer_was_lost_is_settled_by_the_marker(local_client, deleting, monkeypatch):
    with local_client() as client:
        confirm(client, "integration-user")
        lose_the_commit_answer(monkeypatch)
        started, token = ask(client)
        assert started.status_code == 202, "the marker proves the commit went through"
        row = marker(client, "integration-user")
        assert row is not None and ledger_events(row.deletion_id) == ["intent", "accepted"]
        assert status_of(client, token).json()["state"] == "in_progress"


def test_a_commit_that_failed_without_an_answer_is_closed_once_the_marker_is_known_missing(
        local_client, deleting, monkeypatch):
    with local_client() as client:
        confirm(client, "integration-user")
        lose_the_commit_answer(monkeypatch, commit=False)
        assert ask(client)[0].status_code == 500
        assert marker(client, "integration-user") is None
        [entry] = Ledger(settings.account_deletion_ledger_path).entries_sync().values()
        assert entry.state == "aborted" and client.get("/auth/me").status_code == 200


def test_when_even_the_check_fails_the_intent_stays_open_for_the_worker(local_client, deleting, monkeypatch):
    with local_client() as client:
        confirm(client, "integration-user")
        lose_the_commit_answer(monkeypatch)

        async def unknown(book, deletion_id, user_id):
            return False                   # as if the database couldn't be reached to check
        real_committed = deletion.committed
        monkeypatch.setattr(deletion, "committed", unknown)
        assert ask(client)[0].status_code == 500
        monkeypatch.setattr(deletion, "committed", real_committed)
        row = marker(client, "integration-user")
        assert row is not None and ledger_events(row.deletion_id) == ["intent"], "not closed as aborted"
        run(client, deletion.sync_ledger)
        assert ledger_events(row.deletion_id) == ["intent", "accepted"], "the worker found the marker"


def test_an_open_intent_without_a_marker_is_never_closed_by_its_age_alone(local_client, deleting, caplog):
    """It can't be told apart from an acceptance a restored database has forgotten: reconciling quarantines
    it, or an operator releases it. It never deletes anything."""
    with local_client() as client:
        book = Ledger(settings.account_deletion_ledger_path)
        fresh, old = str(uuid4()), str(uuid4())
        book.append_sync("intent", fresh, "supabase:fresh", utcnow(), "a" * 64)
        book.append_sync("intent", old, "supabase:old", utcnow() - timedelta(days=2), "b" * 64)
        with caplog.at_level(logging.WARNING, logger="app.services.account_deletion"):
            run(client, deletion.sync_ledger)
        entries = book.entries_sync()
        assert entries[fresh].state == entries[old].state == "intent"
        assert marker(client, "supabase:old") is None, "an open intent never deletes anything"
        reported = [record for record in caplog.records if record.getMessage() == "account_deletion_intents_unresolved"]
        assert [record.event_fields for record in reported] == [{"count": 1}], "only the old one, by count"
        assert "supabase:old" not in caplog.text and old not in caplog.text


def test_an_intent_is_closed_when_a_later_deletion_of_the_account_was_accepted(local_client, deleting):
    with local_client() as client:
        book = Ledger(settings.account_deletion_ledger_path)
        earlier = str(uuid4())
        book.append_sync("intent", earlier, "integration-user", utcnow() - timedelta(hours=1), "c" * 64)
        confirm(client, "integration-user")
        assert ask(client)[0].status_code == 202
        run(client, deletion.sync_ledger)
        assert book.entries_sync()[earlier].state == "aborted"


def test_a_rollback_this_process_saw_is_closed_by_the_worker_once_the_ledger_is_back(
        local_client, deleting, monkeypatch):
    from app.repositories import sessions as session_repository
    with local_client() as client:
        confirm(client, "integration-user")

        async def broken(*args, **kwargs):
            raise RuntimeError("synthetic database failure")
        monkeypatch.setattr(session_repository, "revoke_all", broken)
        failing_ledger(monkeypatch, {"aborted"})
        assert ask(client)[0].status_code == 500
        [entry] = Ledger(settings.account_deletion_ledger_path).entries_sync().values()
        assert entry.state == "intent" and entry.deletion_id in deletion._unclosed
        mended_ledger(monkeypatch)
        run(client, deletion.sync_ledger)
        assert Ledger(settings.account_deletion_ledger_path).entries_sync()[entry.deletion_id].state == "aborted"
        assert deletion._unclosed == {}


# --- The worker: leases, restarts, shutdown ------------------------------------------------------------------

def worker(client, claim=None):
    made = deletion.DeletionWorker(client.app.state.saver)
    if claim:
        made.claim_id = claim
    return made


def claim(client, worker_):
    async def take(db):
        now = utcnow()
        return await repository.claim(db, worker_.claim_id, now, now + worker_.lease)
    with fence.lifted():
        return in_db(client, take)


def expire_lease(client, user_id):
    set_marker(client, user_id, claimed_until=utcnow() - timedelta(seconds=5))


def test_an_expired_or_superseded_lease_commits_no_progress(local_client, deleting):
    with local_client() as client:
        in_db(client, lambda db: seed(db, "integration-user"))
        confirm(client, "integration-user")
        ask(client)
        first, second = worker(client), worker(client)
        assert claim(client, first) == ["integration-user"]
        assert claim(client, second) == [], "a live lease can't be taken"
        expire_lease(client, "integration-user")
        assert claim(client, second) == ["integration-user"], "an expired one can"
        row = marker(client, "integration-user")
        with pytest.raises(deletion.LeaseLost):
            run(client, first.stage_accept, row)
        assert marker(client, "integration-user").stage == "accept", "the first worker recorded nothing"

        async def erase_one_batch_then_check():
            async with session.SessionLocal() as db:
                table, column, condition = repository.plan("integration-user")[-1]
                assert await repository.erase_batch(db, column, condition, 10) == 1
                await first.advance(db, "integration-user")
        with fence.lifted(), pytest.raises(deletion.LeaseLost):
            run(client, erase_one_batch_then_check)
        assert in_db(client, lambda db: db.get(User, "integration-user")) is not None, \
            "the batch it deleted was rolled back with the failed lease check"
        run(client, second.run, "integration-user")
        assert marker(client, "integration-user").status == "completed"


def test_a_stale_worker_cannot_complete_a_deletion(local_client, deleting):
    with local_client() as client:
        confirm(client, "integration-user")
        ask(client)
        stale, current = worker(client), worker(client)
        claim(client, stale)

        set_marker(client, stage="record")
        expire_lease(client, "integration-user")
        claim(client, current)
        row = marker(client, "integration-user")
        with pytest.raises(deletion.LeaseLost):
            run(client, stale.stage_record, row)
        row = marker(client, "integration-user")
        assert row.status == "pending" and row.completed_at is None and row.claim_id == current.claim_id


def test_a_restarted_worker_resumes_at_the_saved_stage(local_client, deleting):
    mine = supabase_account()
    deleting.identities.add(identity(mine))
    with local_client(user_id=mine) as client:
        confirm(client, mine)
        ask(client)
        crashed = worker(client)
        claim(client, crashed)
        for stage in ("accept", "erase", "checkpoints", "verify", "provider"):
            row = marker(client, mine)
            assert row.stage == stage
            run(client, deletion.STAGE_RUNNERS[stage], crashed, row)
        assert marker(client, mine).stage == "confirm" and deleting.calls.count(("delete", identity(mine))) == 1
        # The process stops here without handing the claim back; another starts after the lease runs out.
        expire_lease(client, mine)
        tick(client)
        row = marker(client, mine)
        assert row.status == "completed" and deleting.calls.count(("delete", identity(mine))) == 1, \
            "the restarted worker went on from confirm, without deleting again"


def test_shutdown_hands_the_claim_back_without_counting_an_attempt(local_client, deleting):
    with local_client() as client:
        confirm(client, "integration-user")
        ask(client)
        stopping = worker(client)
        claim(client, stopping)
        stopping.stopping = True
        run(client, stopping.run, "integration-user")
        row = marker(client, "integration-user")
        assert row.stage == "accept" and row.attempts == 0
        assert claim(client, worker(client)) == ["integration-user"], "another worker can go on at once"


def test_the_lifespan_worker_finishes_a_deletion_on_its_own(local_client, deleting, monkeypatch):
    import time
    monkeypatch.setattr(settings, "account_deletion_worker_enabled", True)
    with local_client() as client:
        confirm(client, "integration-user")
        _, token = ask(client)
        for _ in range(100):
            if status_of(client, token).json()["state"] == "completed":
                break
            time.sleep(0.05)
        assert status_of(client, token).json()["state"] == "completed"
    assert deletion._wake is None, "stopped with the app"


# --- The identity provider -----------------------------------------------------------------------------------

def test_provider_timeouts_are_retried_with_backoff_and_never_reported_complete(local_client, deleting):
    mine = supabase_account()
    deleting.identities.add(identity(mine))
    deleting.failures = ["provider_timeout", "provider_http_503"]
    with local_client(user_id=mine) as client:
        confirm(client, mine)
        _, token = ask(client)
        tick(client)
        row = marker(client, mine)
        assert (row.stage, row.attempts, row.last_error) == ("provider", 1, "provider_timeout")
        assert deletion.as_utc(row.next_run_at) > utcnow() + timedelta(seconds=20), "backoff before the next try"
        assert status_of(client, token).json()["step"] == "signing_in"
        tick(client)
        assert marker(client, mine).attempts == 1, "not due yet"
        due_now(client, mine)
        tick(client)
        row = marker(client, mine)
        assert (row.stage, row.attempts, row.last_error) == ("provider", 2, "provider_http_503")
        due_now(client, mine)
        tick(client)
        assert marker(client, mine).status == "completed"
        assert deletion.backoff(1) < deletion.backoff(5) <= timedelta(seconds=deletion.MAX_BACKOFF_SECONDS)


def test_a_delete_that_leaves_the_identity_is_not_complete(local_client, deleting):
    mine = supabase_account()
    deleting.identities.add(identity(mine))
    deleting.keep_after_delete = 1
    with local_client(user_id=mine) as client:
        confirm(client, mine)
        ask(client)
        tick(client)
        row = marker(client, mine)
        assert (row.status, row.stage, row.last_error) == ("pending", "provider", "provider_still_present")
        due_now(client, mine)
        tick(client)
        assert marker(client, mine).status == "completed"


IDENTITY = "4b0c2a7e-5f7d-4f6e-9a3e-2d1c0b9a8f70"


def admin(monkeypatch, handler):
    monkeypatch.setattr(settings, "supabase_url", "https://project.example.test")
    monkeypatch.setattr(settings, "supabase_secret_key", SecretStr("sb_secret_synthetic_value"))
    seen = []

    def record(request):
        seen.append(request)
        return handler(request)
    return supabase_admin.SupabaseAdmin(transport=httpx.MockTransport(record)), seen


@pytest.mark.parametrize("answer, expected", [
    (httpx.Response(200, json={"id": IDENTITY, "email": "x@example.test"}), "present"),
    (httpx.Response(404, json={"code": 404, "error_code": "user_not_found", "msg": "User not found"}), "absent"),
    (httpx.Response(404, text="<html>not here</html>"), "provider_http_404"),
    (httpx.Response(404, json={"error_code": "not_found"}), "provider_http_404"),
    (httpx.Response(200, json={"id": "00000000-0000-4000-8000-000000000000"}), "provider_identity_mismatch"),
    (httpx.Response(200, text="not json"), "provider_body"),
    (httpx.Response(200, json=[]), "provider_body"),
    (httpx.Response(401, json={}), "provider_http_401"),
    (httpx.Response(429, json={}), "provider_http_429"),
    (httpx.Response(500, json={}), "provider_http_500"),
    (httpx.Response(302, headers={"location": "https://elsewhere.example.test"}), "provider_http_302"),
])
def test_only_exact_answers_from_supabase_count(monkeypatch, answer, expected):
    client, _ = admin(monkeypatch, lambda request: answer)
    if expected in ("present", "absent"):
        assert asyncio.run(client.find(IDENTITY)) == expected
    else:
        with pytest.raises(supabase_admin.ProviderUncertain) as uncertain:
            asyncio.run(client.find(IDENTITY))
        assert uncertain.value.reason == expected


def test_supabase_requests_are_exact_and_keep_the_secret_key_private(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)

    def answer(request):
        if request.method == "DELETE":
            return httpx.Response(200, json={})
        return httpx.Response(404, json={"error_code": "user_not_found"})
    client, seen = admin(monkeypatch, answer)
    assert asyncio.run(client.delete(IDENTITY)) == "deleted"
    assert asyncio.run(client.find(IDENTITY)) == "absent"
    delete_request, find_request = seen
    assert str(delete_request.url) == f"https://project.example.test/auth/v1/admin/users/{IDENTITY}"
    assert json.loads(delete_request.content) == {"should_soft_delete": False}
    assert delete_request.headers["apikey"] == "sb_secret_synthetic_value"
    assert delete_request.headers["authorization"] == "Bearer sb_secret_synthetic_value"
    assert find_request.method == "GET" and not find_request.content
    with pytest.raises(ValueError):
        asyncio.run(client.find("../../admin/users"))
    assert "sb_secret_synthetic_value" not in repr(settings) and "sb_secret_synthetic_value" not in str(settings.model_dump())
    assert all("sb_secret_synthetic_value" not in record.getMessage() for record in caplog.records)


def test_a_timeout_or_network_error_is_uncertain(monkeypatch):
    for error, reason in ((httpx.ReadTimeout("slow"), "provider_timeout"), (httpx.ConnectError("down"), "provider_network")):
        def fail(request, error=error):
            raise error
        client, _ = admin(monkeypatch, fail)
        with pytest.raises(supabase_admin.ProviderUncertain) as uncertain:
            asyncio.run(client.delete(IDENTITY))
        assert uncertain.value.reason == reason
    monkeypatch.setattr(settings, "supabase_url", "http://insecure.example.test")
    with pytest.raises(supabase_admin.ProviderUncertain) as uncertain:
        asyncio.run(supabase_admin.SupabaseAdmin().find(IDENTITY))
    assert uncertain.value.reason == "provider_not_configured"


# --- Work in flight when a deletion lands --------------------------------------------------------------------

def test_a_turn_waiting_on_its_provider_cannot_write_after_the_deletion(local_client, fake_models, deleting, monkeypatch):
    """The companion's reply arrives after the deletion was accepted: its checkpoint and saved details are
    refused, and the reservation it held still comes back off the total across accounts."""
    with local_client() as client:
        chat_turn(client, "c1")
        confirm(client, "integration-user")
        digest = session_hash(client)
        before = checkpoints(client, "integration-user:")
        original = chat.invoke_graph

        async def slow_reply(*args):
            await deletion.start("integration-user", digest, CONFIRM, status_token())
            return await original(*args)
        monkeypatch.setattr(chat, "invoke_graph", slow_reply)
        totals_before = in_db(client, totals)
        late = client.post("/chat", json={"persona": "friend", "message": "Still there?", "conversation_id": "c1",
                                          "turn_id": "late-turn-1"})
        assert late.status_code == 410 and late.json()["code"] == "account_deleted", late.text
        assert checkpoints(client, "integration-user:") == before, "no checkpoint written after the marker"
        assert in_db(client, totals) == totals_before, "the turn's reservation was given back to the total"
        tick(client)
        assert checkpoints(client, "integration-user:") == 0
        assert in_db(client, lambda db: remaining(db, "integration-user")) == {}


def test_every_write_path_is_refused_once_the_deletion_lands_after_sign_in(local_client, fake_models, deleting,
                                                                          monkeypatch):
    """A request that was already signed in when the deletion committed: every feature's write fails closed
    and writes nothing, whatever it is (profile, Diary, Mood Insights, Memory Lane, Group Chats, games,
    Relax Together, chats and their context, sign-out). The sessions the requests use are left in place by
    the stand-in deletion, so each write is reached."""
    from tests.test_diary_api import entry
    from tests.test_moods_api import checkin
    monkeypatch.setattr(settings, "diary_cloud_enabled", True)
    monkeypatch.setattr(settings, "mood_cloud_enabled", True)
    with local_client() as client:
        assert client.put("/profile", json={"preferred_name": "Asha", "age": 30}).status_code == 200
        diary = client.put("/diary/settings", json={"enabled": True, "consent": True}).json()["generation"]
        moods = client.put("/moods/settings", json={"enabled": True, "consent": True}).json()["generation"]
        chat_turn(client, "c1")
        before = in_db(client, table_counts)

        async def signed_in_then_deleted(request: Request):
            # Each request is signed in before the deletion commits, and the deletion commits before it writes.
            with fence.lifted():
                async with session.SessionLocal() as db:
                    await db.execute(delete(AccountDeletion))
                    await db.commit()
            account = await auth.current_account(request)
            with fence.lifted():
                async with session.SessionLocal() as db:
                    now = utcnow()
                    db.add(AccountDeletion(user_id=account.id, deletion_id=str(uuid4()), status_token_hash="c" * 64,
                                           requested_at=now, next_run_at=now, updated_at=now,
                                           provider_status="not_applicable"))
                    await db.commit()
            return account
        client.app.dependency_overrides[auth.current_account] = signed_in_then_deleted
        try:
            writes = [
                ("put", "/profile", {"preferred_name": "Changed", "age": 31}),
                ("post", "/diary/entries", {**entry(), "generation": diary}),
                ("put", "/diary/settings", {"enabled": False, "consent": False}),
                ("post", "/moods/checkins", {**checkin(), "generation": moods}),
                ("post", "/memories", {"persona": "meera", "kind": "preference",
                                       "quote": "I prefer short answers in the evening"}),
                ("put", "/memories/settings", {"paused": True}),
                ("post", "/groups", {"name": "Late", "members": ["maa", "papa"], "request_id": "req-late-group1"}),
                ("post", "/games/matches", {"game": "tic-tac-toe", "companion": "aarav", "difficulty": "beginner",
                                            "first": "human", "request_id": "late-match-0001"}),
                ("post", "/relax/sessions", {"request_id": "req-late-relax", "activity": "breathing"}),
                ("post", "/chat", {"persona": "friend", "message": "Late", "conversation_id": "c1",
                                   "turn_id": "late-turn-2"}),
                ("post", "/chat/conversations/delete", {"scope": "all", "confirm": "delete-all"}),
                ("post", "/auth/logout", None),
            ]
            for method, path, body in writes:
                response = getattr(client, method)(path, **({"json": body} if body is not None else {}))
                assert response.status_code == 410 and response.json()["code"] == "account_deleted", \
                    (path, response.status_code, response.text)
        finally:
            client.app.dependency_overrides.clear()
        after = in_db(client, table_counts)
        assert {name: count for name, count in after.items() if name != "account_deletions"} == \
            {name: count for name, count in before.items() if name != "account_deletions"}


def test_a_detached_task_keeps_its_account_fence(local_client, deleting):
    """Game turns and group replies finish in tasks of their own; those tasks inherit the account's fence."""
    with local_client() as client:
        in_db(client, lambda db: seed(db, "integration-user"))

        async def scenario():
            with fence.account("integration-user"):
                started = asyncio.Event()
                proceed = asyncio.Event()

                async def background_write():
                    async with session.SessionLocal() as db:
                        user = await db.get(User, "integration-user")
                        user.name = "Changed later"
                        started.set()
                        await proceed.wait()
                        await db.commit()
                task = asyncio.create_task(background_write())
            await started.wait()
            with fence.lifted():
                async with session.SessionLocal() as db:
                    now = utcnow()
                    db.add(AccountDeletion(user_id="integration-user", deletion_id=str(uuid4()),
                                           status_token_hash="d" * 64, requested_at=now, next_run_at=now,
                                           updated_at=now, provider_status="not_applicable"))
                    await db.commit()
            proceed.set()
            with pytest.raises(fence.AccountDeleting):
                await task
        run(client, scenario)
        assert in_db(client, lambda db: db.get(User, "integration-user")).name == "Asha"


def test_near_prefix_accounts_and_their_checkpoints_are_untouched(local_client, sign_in_test_account, fake_models,
                                                                 deleting):
    """IDs that start the same way as the deleted account's. (No account ID is another's followed by ":":
    sign-in makes every ID `supabase:<uuid>`, so a thread ID's account prefix is unambiguous.)"""
    with local_client(user_id=None) as client:
        cookies = {}
        for user_id in ("user-a", "user-a2", "user-a-b", "user"):
            cookies[user_id] = sign_in_as(client, sign_in_test_account, user_id)
            chat_turn(client, "same")
            in_db(client, lambda db, user_id=user_id: seed(db, user_id, tag=user_id.replace(":", "-")))
        kept = {user_id: (in_db(client, lambda db, user_id=user_id: remaining(db, user_id)),
                          checkpoints(client, f"{user_id}:")) for user_id in ("user-a2", "user-a-b", "user")}
        assert all(threads for _, threads in kept.values())
        use(client, cookies["user-a"])
        confirm(client, "user-a")
        assert ask(client)[0].status_code == 202
        tick(client)
        assert marker(client, "user-a").status == "completed" and marker(client, "user-a").provider_status == "not_applicable"
        assert in_db(client, lambda db: remaining(db, "user-a")) == {}
        assert checkpoints(client, "user-a:") == 0
        for user_id, (rows, threads) in kept.items():
            assert in_db(client, lambda db, user_id=user_id: remaining(db, user_id)) == rows, user_id
            assert checkpoints(client, f"{user_id}:") == threads, user_id


def test_verify_sends_the_deletion_back_to_erase_when_rows_reappear(local_client, deleting):
    with local_client() as client:
        confirm(client, "integration-user")
        ask(client)
        stages = worker(client)
        claim(client, stages)
        for stage in ("accept", "erase", "checkpoints"):
            run(client, deletion.STAGE_RUNNERS[stage], stages, marker(client, "integration-user"))
        in_db(client, lambda db: seed(db, "integration-user"))       # e.g. a write the fence didn't see
        with pytest.raises(deletion.StageFailed):
            run(client, stages.stage_verify, marker(client, "integration-user"))
        assert marker(client, "integration-user").stage == "erase"
        expire_lease(client, "integration-user")
        due_now(client, "integration-user")
        tick(client)
        assert marker(client, "integration-user").status == "completed"
        assert in_db(client, lambda db: remaining(db, "integration-user")) == {}


# --- Usage totals, sign-in, retention ------------------------------------------------------------------------

def test_global_usage_totals_stay_exact_with_a_reservation_in_flight(local_client, deleting):
    with local_client() as client:
        async def reserve():
            with fence.account("integration-user"):
                async with session.SessionLocal() as db:
                    return await usage.reserve(db, "integration-user", usage.CHAT_TURNS)
        reservation = run(client, reserve)
        held = in_db(client, totals)
        confirm(client, "integration-user")
        ask(client)

        async def release_and_record():
            with fence.account("integration-user"):
                async with session.SessionLocal() as db:
                    await usage.release(db, reservation)
                async with session.SessionLocal() as db:
                    with pytest.raises(fence.AccountDeleting):
                        await usage.record(db, "integration-user", usage.CHAT_TOKENS, 40)
        run(client, release_and_record)
        after = dict(((provider, metric), quantity) for _, provider, metric, quantity in in_db(client, totals))
        held = dict(((provider, metric), quantity) for _, provider, metric, quantity in held)
        assert after[("groq", "chat_turns")] == held[("groq", "chat_turns")] - 1, "the reservation came back"
        assert after[("groq", "chat_tokens")] == held.get(("groq", "chat_tokens"), 0) + 40, "measured usage counted"
        tick(client)
        mine = in_db(client, lambda db: db.scalar(select(ProviderUsage.id).where(ProviderUsage.user_id == "integration-user")))
        assert mine is None and dict(((p, m), q) for _, p, m, q in in_db(client, totals)) == after


def test_sign_in_is_refused_while_an_account_is_being_deleted(local_client, deleting, monkeypatch):
    from tests.test_account_sessions import CODE, EMAIL, USER_ID
    account = f"supabase:{USER_ID}"
    deleting.identities.add(USER_ID)
    monkeypatch.setattr(auth.settings, "supabase_url", "https://saathi.example.com")
    monkeypatch.setattr(auth.settings, "supabase_publishable_key", "test-publishable-key")
    async_client = httpx.AsyncClient

    def reply(request):
        if request.url.path == "/auth/v1/otp":
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"user": {"id": USER_ID, "email": EMAIL}, "access_token": "provider-only"})
    monkeypatch.setattr(auth.httpx, "AsyncClient", lambda **opts: async_client(transport=httpx.MockTransport(reply), **opts))
    with local_client(user_id=account) as client:
        confirm(client, account)
        assert ask(client)[0].status_code == 202
        refused = client.post("/auth/verify-code", json={"email": EMAIL, "code": CODE})
        assert refused.status_code == 403 and refused.json()["code"] == "account_deleted"
        assert in_db(client, lambda db: db.scalar(select(AuthSession.token_hash))) is None


def test_completed_deletions_are_forgotten_after_the_backup_horizon_and_margin(local_client, deleting, monkeypatch):
    with local_client() as client:
        confirm(client, "integration-user")
        _, token = ask(client)
        tick(client)
        row = marker(client, "integration-user")
        assert status_of(client, token).json()["available_until"]
        horizon = settings.account_deletion_backup_days + settings.account_deletion_margin_days

        set_marker(client, completed_at=utcnow() - timedelta(days=horizon - 1))
        run(client, deletion.prune)
        assert marker(client, "integration-user") is not None, "kept within the horizon"
        set_marker(client, completed_at=utcnow() - timedelta(days=horizon + 1))
        book = Ledger(settings.account_deletion_ledger_path)
        # Run the prune as if the horizon and margin had passed since the deletion: the marker goes, then the
        # ledger's lines for it (compaction, never past the watermark), without rewriting any line's time.
        later = utcnow() + timedelta(days=horizon + 2)
        with monkeypatch.context() as scoped:
            scoped.setattr(deletion, "utcnow", lambda: later)
            scoped.setattr(settings, "ledger_compact_min_lines", 1)
            assert run(client, deletion.prune) == 1
        assert guard.verified, "the compacted ledger still verifies against the watermark"
        assert marker(client, "integration-user") is None and row.deletion_id not in book.entries_sync()
        assert status_of(client, token).status_code == 404


def test_the_erase_plan_covers_every_table():
    assert repository.coverage() == set()
