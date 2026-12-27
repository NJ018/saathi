"""Account deletion and the account fence on a real PostgreSQL: advisory-lock ordering between a running
transaction and a deletion, bounded lock and pool waits (including the nested-transaction cycle PostgreSQL
can't see), the fenced checkpoint saver, a whole deletion beside an account that is kept, workers and
requests at once, the 0010 and 0011 migrations, and reconciling a pg_dump backup restored after a deletion.
Every account, message and ledger is synthetic; the Supabase admin API is a double.

Not part of the normal run. Point it at a disposable database whose name contains "test", as for
tests/smoke_postgres.py (same fixture, same rules: a schema of its own per test, never another database).
The restore test also needs pg_dump and pg_restore, on PATH or in SAATHI_TEST_PG_BIN:

    SAATHI_TEST_POSTGRES_URL='postgresql+psycopg://user@/saathi_test?host=/path/to/socket&port=55437' \\
    SAATHI_TEST_PG_BIN=/path/to/postgresql/bin \\
        python -m pytest tests/smoke_postgres_deletion.py
"""
import asyncio
import os
import shutil
import subprocess
import time
from contextlib import asynccontextmanager
from datetime import date, timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy import delete, func, inspect, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, TimeoutError as PoolTimeout
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.errors import AppError
from app.db import fence, migrate, session
from app.db.fence import AccountDeleting, FenceBusy
from app.db.models import AccountDeletion, AuthSession, Base, ProviderUsage, User, utcnow
from app.graph.builder import build_graph
from app.graph.fenced_saver import FencedPostgresSaver
from app.repositories import account_deletion as repository
from app.services import account_deletion as deletion
from app.services import conversations, deletion_reconcile
from app.services.conversations import UnfencedCheckpoint
from app.services.ledger_guard import LedgerRefused, guard, load_binding
from app.services.deletion_ledger import Ledger
from tests.deletion_helpers import enable_deletion, grant, identity, seed, status_token, supabase_account
from tests.smoke_postgres import disposable_url, on_postgres  # noqa: F401  (the fixture)

CHECKPOINT_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")


# --- Helpers -------------------------------------------------------------------------------------------------

async def adult(user_id: str | None = None) -> str:
    user_id = user_id or supabase_account()
    with fence.lifted():
        async with session.SessionLocal() as db:
            db.add(User(id=user_id, name="Asha", is_adult=True, age=30, preferred_language="english"))
            await db.commit()
    return user_id


def marker_row(user_id: str, **values) -> AccountDeletion:
    now = utcnow()
    return AccountDeletion(**{"user_id": user_id, "deletion_id": str(uuid4()), "status_token_hash": uuid4().hex * 2,
                              "requested_at": now, "next_run_at": now, "updated_at": now,
                              "provider_status": "pending", **values})


async def insert_marker(user_id: str, **values) -> AccountDeletion:
    with fence.lifted():
        async with session.SessionLocal() as db:
            row = marker_row(user_id, **values)
            db.add(row)
            await db.commit()
    return row


async def signed_in(user_id: str) -> str:
    """A sign-in session for the account with a fresh delete_account confirmation: its token hash."""
    token_hash, now = sha256(os.urandom(16)).hexdigest(), utcnow()
    with fence.lifted():
        async with session.SessionLocal() as db:
            db.add(AuthSession(token_hash=token_hash, user_id=user_id, email="synthetic@example.test",
                               expires_at=now + timedelta(days=1), created_at=now, last_seen_at=now))
            await db.commit()
            await grant(db, token_hash, user_id)
    return token_hash


async def current_schema(engine) -> str:
    async with engine.connect() as connection:
        return (await connection.execute(text("SELECT current_schema()"))).scalar()


@asynccontextmanager
async def savers(engine):
    """The fenced saver the backend uses, and a plain one for writing older conversations, in the test's schema."""
    url = make_url(disposable_url()).set(drivername="postgresql")
    conninfo = url.update_query_dict({"options": f"-csearch_path={await current_schema(engine)}"}) \
        .render_as_string(hide_password=False)
    async with FencedPostgresSaver.from_conn_string(conninfo) as fenced, \
            AsyncPostgresSaver.from_conn_string(conninfo) as plain:
        await fenced.setup()
        yield fenced, plain


async def old_conversation(plain, thread_id: str) -> None:
    """Checkpoints, blobs, a pending write and a nested namespace for one thread, as LangGraph writes them."""
    graph = build_graph(checkpointer=plain)
    config = {"configurable": {"thread_id": thread_id}}
    await graph.aupdate_state(config, {"messages": [HumanMessage("Synthetic words"), AIMessage("Synthetic reply")]},
                              as_node="finalize")
    latest = (await plain.aget_tuple(config)).config
    await plain.aput_writes(latest, [("messages", "synthetic pending write")], "task-1")
    await plain.aput({"configurable": {"thread_id": thread_id, "checkpoint_ns": "inner"}}, empty_checkpoint(),
                     {"source": "update", "step": 1, "parents": {}}, {})


async def checkpoint_rows(engine, prefix: str) -> dict[str, int]:
    counts = {}
    async with engine.connect() as connection:
        for table in CHECKPOINT_TABLES:
            counts[table] = (await connection.execute(
                text(f"SELECT count(*) FROM {table} WHERE left(thread_id, length(:prefix)) = :prefix"),
                {"prefix": prefix})).scalar()
    return counts


async def rows_for(user_id: str) -> dict[str, int]:
    with fence.lifted():
        async with session.SessionLocal() as db:
            counts = await repository.remaining(db, user_id)
            await db.commit()
    return counts


async def totals() -> list[tuple]:
    with fence.lifted():
        async with session.SessionLocal() as db:
            rows = (await db.execute(select(ProviderUsage.metric, ProviderUsage.quantity)
                                     .where(ProviderUsage.user_id == "*").order_by(ProviderUsage.metric))).all()
            await db.commit()
    return [tuple(row) for row in rows]


async def marker(user_id: str) -> AccountDeletion | None:
    with fence.lifted():
        async with session.SessionLocal() as db:
            row = await repository.get(db, user_id)
            await db.commit()
    return row


def pg_tool(name: str) -> str:
    found = shutil.which(name, path=os.environ.get("SAATHI_TEST_PG_BIN") or None)
    if not found:
        pytest.fail(f"{name} not found: put it on PATH or set SAATHI_TEST_PG_BIN.")
    return found


def connection_args() -> list[str]:
    url = make_url(disposable_url())
    host, port = url.query.get("host", url.host), url.query.get("port", url.port)
    args = ["-d", url.database]
    if host:
        args += ["-h", str(host)]
    if port:
        args += ["-p", str(port)]
    if url.username:
        args += ["-U", url.username]
    return args


# --- The fence's lock ------------------------------------------------------------------------------------------

def test_a_running_fenced_transaction_holds_off_the_deletion_and_every_later_one_is_refused(on_postgres):
    async def scenario(engine):
        mine, other = await adult(), await adult()
        order, seen, holding = [], [], asyncio.Event()

        async def write_slowly():
            with fence.account(mine):
                async with session.SessionLocal() as db:
                    await db.execute(update(User).where(User.id == mine).values(name="Before"))
                    holding.set()
                    await asyncio.sleep(0.5)
                    await db.commit()
                    order.append("write committed")

        async def mark():
            await holding.wait()
            with fence.lifted():
                async with session.SessionLocal() as db:
                    connection = await db.connection()
                    await connection.run_sync(lambda sync: fence.take_exclusive_lock(sync, mine))
                    # Granted only once the write's transaction has ended, so its change is already visible here.
                    seen.append(await db.scalar(select(User.name).where(User.id == mine)))
                    order.append("deletion locked")
                    db.add(marker_row(mine))
                    await db.commit()

        async def other_account():
            await holding.wait()
            with fence.account(other):
                async with session.SessionLocal() as db:
                    await db.execute(update(User).where(User.id == other).values(name="Unaffected"))
                    await db.commit()
                    order.append("other committed")

        await asyncio.gather(write_slowly(), mark(), other_account())
        # The other account never waits. Which of the other two coroutines resumes first after the write's COMMIT
        # is the event loop's choice (both replies arrive together), so the evidence that the deletion waited is
        # what its transaction saw once its lock was granted: the write's committed change.
        assert order[0] == "other committed" and sorted(order[1:]) == ["deletion locked", "write committed"]
        assert seen == ["Before"], "the deletion's lock was granted only after the write committed"
        for attempt in ("write", "read"):
            with pytest.raises(AccountDeleting), fence.account(mine):
                async with session.SessionLocal() as db:
                    if attempt == "write":
                        await db.execute(update(User).where(User.id == mine).values(name="After"))
                    else:
                        await db.execute(select(User.name).where(User.id == mine))
        with fence.account(other):
            async with session.SessionLocal() as db:
                assert await db.scalar(select(User.name).where(User.id == other)) == "Unaffected"
        with fence.lifted():
            async with session.SessionLocal() as db:
                assert await db.scalar(select(User.name).where(User.id == mine)) == "Before"

    on_postgres(scenario)


def test_lock_waits_are_bounded_in_both_directions(on_postgres, monkeypatch):
    monkeypatch.setattr(fence, "LOCK_TIMEOUT_MS", 300)

    async def scenario(engine):
        mine = await adult()
        # A deletion holding the account: a request's transaction gives up instead of queueing forever.
        with fence.lifted():
            async with session.SessionLocal() as holder:
                connection = await holder.connection()
                await connection.run_sync(lambda sync: fence.take_exclusive_lock(sync, mine))
                started = time.monotonic()
                with pytest.raises(FenceBusy), fence.account(mine):
                    async with session.SessionLocal() as db:
                        await db.execute(select(User.id).where(User.id == mine))
                assert 0.25 < time.monotonic() - started < 3
                await holder.rollback()
        # A request's transaction holding it: the deletion's own wait is bounded too.
        with fence.account(mine):
            async with session.SessionLocal() as db:
                await db.execute(select(User.id).where(User.id == mine))
                with fence.lifted():
                    async with session.SessionLocal() as deleter:
                        connection = await deleter.connection()
                        started = time.monotonic()
                        with pytest.raises(FenceBusy):
                            await connection.run_sync(lambda sync: fence.take_exclusive_lock(sync, mine, timeout_ms=300))
                        assert 0.25 < time.monotonic() - started < 3
                        await deleter.rollback()
                await db.commit()

    on_postgres(scenario)


def test_a_nested_fenced_transaction_behind_a_waiting_deletion_fails_within_the_lock_timeout(on_postgres, monkeypatch):
    """The one cycle the ordering allows: a task holding the account's shared lock opens a second fenced
    transaction while a deletion waits for the exclusive lock. The second request queues behind the deletion,
    which waits for the first, which waits for the task. PostgreSQL can't see the last link, so it never
    reports a deadlock: the lock timeout breaks the cycle (and app.db.fence reports the nesting)."""
    monkeypatch.setattr(fence, "LOCK_TIMEOUT_MS", 500)

    async def scenario(engine):
        mine = await adult()
        locked = asyncio.Event()

        async def deleter():
            await locked.wait()
            with fence.lifted():
                async with session.SessionLocal() as db:
                    connection = await db.connection()
                    started = time.monotonic()
                    await connection.run_sync(lambda sync: fence.take_exclusive_lock(sync, mine))
                    waited = time.monotonic() - started
                    db.add(marker_row(mine))
                    await db.commit()
            return waited

        async def request():
            with fence.account(mine):
                async with session.SessionLocal() as outer:
                    await outer.execute(select(User.id).where(User.id == mine))
                    locked.set()
                    await asyncio.sleep(0.2)              # the deletion is queued by now
                    started = time.monotonic()
                    with pytest.raises(FenceBusy):
                        async with session.SessionLocal() as inner:
                            await inner.execute(select(User.id).where(User.id == mine))
                    elapsed = time.monotonic() - started
                    await outer.rollback()
            return elapsed

        elapsed, waited = await asyncio.wait_for(asyncio.gather(request(), deleter()), timeout=20)
        assert 0.4 < elapsed < 3, "the nested transaction gave up after the lock timeout"
        assert waited < 5, "and the deletion went ahead as soon as the outer one ended"
        assert (await marker(mine)) is not None

    on_postgres(scenario)


def test_with_the_pool_used_up_the_waits_end_at_the_pool_timeout_not_in_a_deadlock(on_postgres, monkeypatch):
    async def scenario(engine):
        url = disposable_url()
        small = create_async_engine(url, connect_args={"options": f"-csearch_path={await current_schema(engine)}"},
                                    pool_size=2, max_overflow=0, pool_timeout=1)
        monkeypatch.setattr(session, "SessionLocal", async_sessionmaker(small, expire_on_commit=False))
        try:
            mine = await adult()
            locked = asyncio.Event()

            async def deleter():
                await locked.wait()
                with fence.lifted():
                    async with session.SessionLocal() as db:           # the pool's second connection
                        connection = await db.connection()
                        await connection.run_sync(lambda sync: fence.take_exclusive_lock(sync, mine))
                        db.add(marker_row(mine))
                        await db.commit()

            async def request():
                with fence.account(mine):
                    async with session.SessionLocal() as outer:        # the first
                        await outer.execute(select(User.id).where(User.id == mine))
                        locked.set()
                        await asyncio.sleep(0.2)
                        started = time.monotonic()
                        with pytest.raises(PoolTimeout):
                            async with session.SessionLocal() as inner:
                                await inner.execute(select(User.id))
                        elapsed = time.monotonic() - started
                        await outer.rollback()
                return elapsed

            elapsed, _ = await asyncio.wait_for(asyncio.gather(request(), deleter()), timeout=20)
            assert 0.9 < elapsed < 4
            assert (await marker(mine)) is not None
        finally:
            await small.dispose()

    on_postgres(scenario)


def test_fenced_checkpoint_writes_at_once_on_a_small_pool_all_finish(on_postgres, monkeypatch):
    """Each write holds one application connection while the saver writes on its own: no cycle, only queueing."""
    async def scenario(engine):
        small = create_async_engine(disposable_url(),
                                    connect_args={"options": f"-csearch_path={await current_schema(engine)}"},
                                    pool_size=2, max_overflow=0, pool_timeout=20)
        monkeypatch.setattr(session, "SessionLocal", async_sessionmaker(small, expire_on_commit=False))
        try:
            mine = await adult()
            async with savers(engine) as (fenced, _):
                graph = build_graph(checkpointer=fenced)

                async def write(number):
                    with fence.account(mine):
                        conversation = await conversations.open_turn(mine, "friend", f"c{number}", None)
                        await graph.aupdate_state({"configurable": conversation.configurable()},
                                                  {"messages": [HumanMessage(f"Synthetic {number}")]}, as_node="finalize")

                await asyncio.wait_for(asyncio.gather(*(write(number) for number in range(12))), timeout=60)
            counts = await checkpoint_rows(engine, f"{mine}:friend:c")
            assert counts["checkpoints"] >= 12
        finally:
            await small.dispose()

    on_postgres(scenario)


# --- The fenced saver --------------------------------------------------------------------------------------------

def test_the_fenced_postgres_saver_refuses_writes_after_the_marker_and_for_other_accounts(on_postgres):
    async def scenario(engine):
        mine, other = await adult(), await adult()
        async with savers(engine) as (fenced, _):
            graph = build_graph(checkpointer=fenced)
            with fence.account(mine):
                conversation = await conversations.open_turn(mine, "friend", "c1", None)
                config = {"configurable": conversation.configurable()}
                await graph.aupdate_state(config, {"messages": [HumanMessage("Hello")]}, as_node="finalize")
            assert (await checkpoint_rows(engine, f"{mine}:"))["checkpoints"] >= 1
            with fence.account(other), pytest.raises(UnfencedCheckpoint):
                await graph.aupdate_state(config, {"messages": [HumanMessage("Not mine")]}, as_node="finalize")
            with pytest.raises(UnfencedCheckpoint):            # lifted: no account, no checkpoint
                await graph.aupdate_state(config, {"messages": [HumanMessage("Nobody's")]}, as_node="finalize")
            before = await checkpoint_rows(engine, f"{mine}:")
            await insert_marker(mine)
            with fence.account(mine), pytest.raises(AccountDeleting):
                await graph.aupdate_state(config, {"messages": [HumanMessage("After")]}, as_node="finalize")
            assert await checkpoint_rows(engine, f"{mine}:") == before

    on_postgres(scenario)


# --- A whole deletion --------------------------------------------------------------------------------------------

def test_deleting_one_account_on_postgres_keeps_the_other_the_near_prefix_and_every_total(
        on_postgres, monkeypatch, tmp_path):
    provider = enable_deletion(monkeypatch, tmp_path)
    monkeypatch.setattr(deletion.settings, "account_deletion_batch_rows", 1)       # every table in several batches

    async def scenario(engine):
        await guard.startup()                    # `ledger init` and the binding, as an operator does first
        mine, kept = supabase_account(), supabase_account()
        near = f"{mine}x"                        # starts with the same characters, but is another account
        provider.identities |= {identity(mine), identity(kept)}
        async with session.SessionLocal() as db:
            for user_id, tag in ((mine, "mine"), (kept, "kept"), (near, "near")):
                await seed(db, user_id, tag=tag)
                await seed(db, f"{user_id}-twin", tag=f"{tag}-twin")         # and one more, never touched
        with fence.lifted():
            async with session.SessionLocal() as db:
                db.add(ProviderUsage(user_id="*", usage_date=date.today(), provider="groq", metric="synthetic_total",
                                     quantity=99))
                await db.commit()
        async with savers(engine) as (fenced, plain):
            for user_id in (mine, kept, near):
                await old_conversation(plain, f"{user_id}:friend:old")
                await old_conversation(plain, f"{user_id}:~2:parent:later")
            assert all(count for count in (await checkpoint_rows(engine, f"{mine}:")).values())
            kept_rows, near_rows, global_rows = await rows_for(kept), await rows_for(near), await totals()
            kept_checkpoints, near_checkpoints = await checkpoint_rows(engine, f"{kept}:"), await checkpoint_rows(engine, f"{near}:")

            started = await deletion.start(mine, await signed_in(mine), deletion.CONFIRMATION, status_token())
            assert not started.replayed and started.status.step == "received"
            worker = deletion.DeletionWorker(fenced)
            for _ in range(3):
                await worker.tick()
            row = await marker(mine)
            assert (row.status, row.stage, row.provider_status) == ("completed", "done", "deleted")
            assert await rows_for(mine) == {}
            assert await checkpoint_rows(engine, f"{mine}:") == dict.fromkeys(CHECKPOINT_TABLES, 0)
            assert identity(mine) not in provider.identities and identity(kept) in provider.identities
            assert await rows_for(kept) == kept_rows and await rows_for(near) == near_rows
            assert await checkpoint_rows(engine, f"{kept}:") == kept_checkpoints
            assert await checkpoint_rows(engine, f"{near}:") == near_checkpoints
            assert await totals() == global_rows, "the all-accounts totals are never part of a deletion"
            entries = Ledger(deletion.settings.account_deletion_ledger_path).entries_sync()
            assert entries[row.deletion_id].state == "completed"

    on_postgres(scenario)


def test_workers_at_once_each_take_a_deletion_no_other_holds_and_a_stale_one_records_nothing(on_postgres):
    async def scenario(engine):
        users = [supabase_account() for _ in range(8)]
        for user_id in users:
            await insert_marker(user_id)

        async def claims(claim_id):
            taken = []
            while True:
                with fence.lifted():
                    async with session.SessionLocal() as db:
                        now = utcnow()
                        claimed = await repository.claim(db, claim_id, now, now + timedelta(minutes=5))
                        await db.commit()
                if not claimed:
                    return taken
                taken += claimed

        taken = await asyncio.gather(*(claims(str(uuid4())) for _ in range(5)))
        everything = [user_id for batch in taken for user_id in batch]
        assert sorted(everything) == sorted(users), "each deletion claimed exactly once"

        # The first worker's lease runs out; a second takes the deletion; the first can't record progress.
        first, second, user_id = str(uuid4()), str(uuid4()), users[0]
        with fence.lifted():
            async with session.SessionLocal() as db:
                await db.execute(update(AccountDeletion).where(AccountDeletion.user_id == user_id)
                                 .values(claim_id=first, claimed_until=utcnow() - timedelta(seconds=1)))
                await db.commit()
            async with session.SessionLocal() as db:
                now = utcnow()
                assert await repository.claim(db, second, now, now + timedelta(minutes=5)) == [user_id]
                await db.commit()
            async with session.SessionLocal() as db:
                now = utcnow()
                assert not await repository.advance(db, user_id, first, now, now + timedelta(minutes=5), stage="erase")
                assert not await repository.complete(db, user_id, first, now)
                await db.rollback()
        row = await marker(user_id)
        assert (row.claim_id, row.stage, row.status) == (second, "accept", "pending")

    on_postgres(scenario)


def test_deletion_requests_at_once_accept_exactly_one(on_postgres, monkeypatch, tmp_path):
    enable_deletion(monkeypatch, tmp_path)

    async def scenario(engine):
        await guard.startup()
        mine = await adult()
        session_hash = await signed_in(mine)
        same = status_token()
        tokens = [same] * 4 + [status_token() for _ in range(4)]

        async def ask(token):
            try:
                started = await deletion.start(mine, session_hash, deletion.CONFIRMATION, token)
            except AppError as error:
                return error.code
            return "replayed" if started.replayed else "accepted"

        outcomes = await asyncio.gather(*(ask(token) for token in tokens))
        assert outcomes.count("accepted") == 1 and set(outcomes) <= {"accepted", "replayed", "deletion_started"}
        with fence.lifted():
            async with session.SessionLocal() as db:
                assert await db.scalar(select(func.count()).select_from(AccountDeletion)) == 1
                assert await db.scalar(select(func.count()).select_from(AuthSession)
                                       .where(AuthSession.user_id == mine)) == 0
                await db.commit()
        states = [entry.state for entry in Ledger(deletion.settings.account_deletion_ledger_path).entries_sync().values()]
        assert states.count("accepted") == 1 and set(states) <= {"accepted", "aborted"}

    on_postgres(scenario)


# --- Migrations ----------------------------------------------------------------------------------------------------

def test_0010_and_0011_keep_rows_match_the_models_and_refuse_unsafe_downgrades(on_postgres):
    async def scenario(engine):
        async def alembic(action, revision):
            async with engine.begin() as connection:
                await connection.run_sync(lambda sync: getattr(command, action)(migrate.alembic_config(sync), revision))

        async def execute(*statements):
            async with engine.begin() as connection:
                for statement in statements:
                    await connection.execute(text(statement))

        async def tables():
            async with engine.connect() as connection:
                return await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))

        await alembic("upgrade", "0009_auth_session_details")
        await execute("INSERT INTO users (id, name, is_adult, created_at) VALUES ('supabase:old', 'Asha', true, now())",
                      "INSERT INTO auth_sessions (token_hash, user_id, email, expires_at) VALUES "
                      f"('{'a' * 64}', 'supabase:old', 'old@example.test', now() + interval '1 day')")
        await migrate.migrate_database()
        async with engine.connect() as connection:
            differences, checks, uniques, where = await connection.run_sync(lambda conn: (
                compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata),
                {check["name"] for table in ("conversation_threads", "account_deletions")
                 for check in inspect(conn).get_check_constraints(table)},
                {unique["name"] for unique in inspect(conn).get_unique_constraints("account_deletions")},
                {index["name"]: index.get("dialect_options", {}).get("postgresql_where")
                 for table in ("conversation_threads", "account_deletions") for index in inspect(conn).get_indexes(table)}))
        assert differences == [] and await migrate.current_revision() == "0012_deployment_ledger"
        assert checks == {"ck_conversation_threads_generations", "ck_account_deletions_status", "ck_account_deletions_stage",
                          "ck_account_deletions_provider", "ck_account_deletions_completed", "ck_account_deletions_attempts"}
        assert uniques == {"uq_account_deletions_deletion_id", "uq_account_deletions_status_token"}
        assert "deleted_generation" in where["ix_conversation_threads_unpurged"] and "pending" in where["ix_account_deletions_due"]
        async with engine.connect() as connection:
            assert (await connection.execute(text("SELECT count(*) FROM auth_sessions"))).scalar() == 1
            assert (await connection.execute(text("SELECT count(*) FROM conversation_threads"))).scalar() == 0

        thread = ("INSERT INTO conversation_threads (thread_key, user_id, history_key, generation, deleted_generation, "
                  "purged_generation, created_at, updated_at) VALUES ('supabase:old:friend', 'supabase:old', 'friend', {}, "
                  "{}, {}, now(), now())")
        with pytest.raises(IntegrityError):
            await execute(thread.format(1, 2, 0))
        with pytest.raises(IntegrityError):
            await execute("INSERT INTO account_deletions (user_id, deletion_id, status, status_token_hash, requested_at, "
                          f"next_run_at, updated_at) VALUES ('supabase:old', 'd-1', 'completed', '{'b' * 64}', now(), now(), now())")

        await execute(f"INSERT INTO account_deletions (user_id, deletion_id, status_token_hash, requested_at, next_run_at, "
                      f"updated_at) VALUES ('supabase:old', 'd-1', '{'b' * 64}', now(), now(), now())")
        with pytest.raises(RuntimeError, match="1 account deletion record"):
            await alembic("downgrade", "0010_conversation_threads")
        assert await migrate.current_revision() == "0012_deployment_ledger" and "account_deletions" in await tables()
        await execute("DELETE FROM account_deletions", thread.format(2, 1, 1))
        with pytest.raises(RuntimeError, match="1 conversation"):
            await alembic("downgrade", "0009_auth_session_details")
        # PostgreSQL's DDL is transactional: 0011's drop rolled back with the refusal.
        assert await migrate.current_revision() == "0012_deployment_ledger"
        assert {"conversation_threads", "account_deletions"} <= await tables()
        await execute("DELETE FROM conversation_threads")
        await alembic("downgrade", "0009_auth_session_details")
        assert not {"conversation_threads", "account_deletions"} & await tables()
        async with engine.connect() as connection:
            assert (await connection.execute(text("SELECT count(*) FROM users"))).scalar() == 1
        await migrate.migrate_database()
        assert await migrate.current_revision() == "0012_deployment_ledger"

    on_postgres(scenario, migrated=False)


# --- Restoring a backup --------------------------------------------------------------------------------------------

def test_reconciling_a_restored_pg_dump_redoes_the_deletion_and_keeps_the_other_account(on_postgres, monkeypatch, tmp_path):
    provider = enable_deletion(monkeypatch, tmp_path)
    dump, restore = pg_tool("pg_dump"), pg_tool("pg_restore")

    async def scenario(engine):
        await guard.startup()                    # bound before the nightly backup, as in production
        schema = await current_schema(engine)
        mine, kept = supabase_account(), supabase_account()
        provider.identities |= {identity(mine), identity(kept)}
        async with session.SessionLocal() as db:
            await seed(db, mine, tag="mine")
            await seed(db, kept, tag="kept")
        async with savers(engine) as (_, plain):
            await old_conversation(plain, f"{mine}:friend:old")
            await old_conversation(plain, f"{kept}:friend:old")
        backup = tmp_path / "nightly.dump"
        subprocess.run([dump, "-Fc", "-n", schema, "-f", str(backup), *connection_args()], check=True, capture_output=True)
        kept_rows = await rows_for(kept)

        async with savers(engine) as (fenced, _):
            await deletion.start(mine, await signed_in(mine), deletion.CONFIRMATION, status_token())
            worker = deletion.DeletionWorker(fenced)
            for _ in range(3):
                await worker.tick()
        gone = await marker(mine)
        assert gone.status == "completed" and await rows_for(mine) == {}

        # The database comes back from the nightly backup (and Supabase from the same night).
        await engine.dispose()
        admin = create_async_engine(disposable_url())
        async with admin.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()
        subprocess.run([restore, *connection_args(), str(backup)], check=True, capture_output=True)
        provider.identities.add(identity(mine))
        assert await marker(mine) is None and await rows_for(mine)
        assert (await checkpoint_rows(engine, f"{mine}:"))["checkpoints"] > 0
        assert await deletion.database_behind() == 1
        restored = await load_binding()
        assert restored is not None and restored.head_seq == 0, "the backup's watermark is from before the deletion"
        guard.reset()
        with pytest.raises(LedgerRefused) as refused:          # what the backend's startup does now
            await guard.startup()
        assert refused.value.reason == "database_behind_ledger" and refused.value.count == 1

        await guard.operator_attach()            # `python -m app.accounts reconcile`, with the backend stopped
        async with savers(engine) as (fenced, _):
            report = await deletion_reconcile.reconcile(fenced, deletion.ledger())
        await guard.advance_to_head()
        caught_up = await load_binding()
        assert caught_up.head_seq == guard.seen.head[0] > restored.head_seq
        guard.reset()
        await guard.startup()                    # and the backend starts again
        assert guard.verified
        assert report.exit_code == 0 and report.verified == [gone.deletion_id] and report.sessions_revoked >= 2
        assert await rows_for(mine) == {} and await checkpoint_rows(engine, f"{mine}:") == dict.fromkeys(CHECKPOINT_TABLES, 0)
        assert identity(mine) not in provider.identities and identity(kept) in provider.identities
        assert {table: count for table, count in (await rows_for(kept)).items() if table != "auth_sessions"} == \
            {table: count for table, count in kept_rows.items() if table != "auth_sessions"}
        assert (await checkpoint_rows(engine, f"{kept}:"))["checkpoints"] > 0
        assert await deletion.database_behind() == 0

    on_postgres(scenario)
