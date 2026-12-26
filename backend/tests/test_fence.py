"""The account write fence (app.db.fence) on SQLite: unscoped writes fail closed whatever issues them,
fenced writes stop once a deletion marker exists, and the request-time checks for nested transactions and
transactions held across provider calls. tests/smoke_postgres_deletion.py covers the PostgreSQL locks."""
import asyncio
import subprocess
import sys
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db import fence, migrate, session
from app.db.models import AccountDeletion, Base, User, utcnow


def test_the_production_default_is_strict_and_reports_without_raising():
    """The tests make setup code an operator (tests/conftest.py); a real process starts strict."""
    probe = "from app.db import fence; print(fence.DEFAULT is fence.STRICT, fence.POLICY)"
    output = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True,
                            cwd=str(__import__("pathlib").Path(__file__).resolve().parents[1])).stdout.split()
    assert output == ["True", "log"]


@pytest.fixture
def database(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'fence.db'}")
    monkeypatch.setattr(session, "engine", engine)
    monkeypatch.setattr(session, "SessionLocal", async_sessionmaker(engine, expire_on_commit=False))

    def run(scenario):
        async def wrapped():
            try:
                with fence.lifted():
                    await migrate.migrate_database()
                    async with session.SessionLocal() as db:
                        db.add_all([User(id="user-a", name="A"), User(id="user-b", name="B")])
                        await db.commit()
                return await scenario()
            finally:
                await engine.dispose()
        return asyncio.run(wrapped())
    return run


async def names():
    async with session.SessionLocal() as db:
        return dict((await db.execute(select(User.id, User.name))).all())


async def mark(user_id):
    with fence.lifted():
        async with session.SessionLocal() as db:
            now = utcnow()
            db.add(AccountDeletion(user_id=user_id, deletion_id=str(uuid4()), status_token_hash=uuid4().hex * 2,
                                   requested_at=now, next_run_at=now, updated_at=now, provider_status="not_applicable"))
            await db.commit()


WRITES = {
    "orm": lambda db: db.add(User(id=f"new-{uuid4().hex[:6]}", name="x")),
    "core insert": lambda db: db.execute(insert(User).values(id=f"new-{uuid4().hex[:6]}", name="x")),
    "bulk update": lambda db: db.execute(update(User).values(name="bulk")),
    "raw sql": lambda db: db.execute(text("UPDATE users SET name = 'raw'")),
    "raw delete": lambda db: db.execute(text("DELETE FROM users")),
    "replace": lambda db: db.execute(text("INSERT OR REPLACE INTO users (id, name, is_adult, created_at) VALUES ('user-a', 'r', 0, '2026-12-26 00:00:00')")),
}


@pytest.mark.parametrize("kind", sorted(WRITES))
def test_a_write_outside_any_fence_fails_before_reaching_the_database(database, kind):
    async def scenario():
        before = await names()
        token = fence._state.set(fence.STRICT)
        try:
            with pytest.raises(fence.UnfencedWrite):
                async with session.SessionLocal() as db:
                    result = WRITES[kind](db)
                    if asyncio.iscoroutine(result):
                        await result
                    await db.commit()
        finally:
            fence._state.reset(token)
        assert await names() == before
    database(scenario)


def test_a_direct_connection_is_unfenced_even_inside_an_account_scope(database):
    async def scenario():
        with fence.account("user-a"), pytest.raises(fence.UnfencedWrite):
            async with session.engine.begin() as connection:
                await connection.execute(text("UPDATE users SET name = 'direct' WHERE id = 'user-a'"))
        assert (await names())["user-a"] == "A"
    database(scenario)


def test_a_transaction_fenced_for_one_account_cant_write_under_another(database):
    async def scenario():
        with fence.account("user-a"):
            db = session.SessionLocal()
            await db.execute(select(User.id))                     # begins, fenced for user-a
            with fence.account("user-b"), pytest.raises(fence.UnfencedWrite):
                await db.execute(update(User).where(User.id == "user-b").values(name="crossed"))
            await db.rollback()
            await db.close()
        assert (await names())["user-b"] == "B"
    database(scenario)


def test_fenced_writes_work_until_the_marker_and_stop_after_it(database):
    async def scenario():
        with fence.account("user-a"):
            async with session.SessionLocal() as db:
                await db.execute(update(User).where(User.id == "user-a").values(name="before"))
                await db.commit()
        await mark("user-a")
        for kind in WRITES:
            if kind in ("raw delete", "bulk update"):
                continue
            with fence.account("user-a"), pytest.raises(fence.AccountDeleting):
                async with session.SessionLocal() as db:
                    result = WRITES[kind](db)
                    if asyncio.iscoroutine(result):
                        await result
                    await db.commit()
        with fence.account("user-b"):
            async with session.SessionLocal() as db:
                await db.execute(update(User).where(User.id == "user-b").values(name="still fine"))
                await db.commit()
        assert await names() == {"user-a": "before", "user-b": "still fine"}
    database(scenario)


def test_a_write_already_in_progress_when_the_marker_commits_is_rolled_back(database):
    """SQLite: the check runs at commit, after the write took the database's write lock."""
    async def scenario():
        with fence.account("user-a"):
            db = session.SessionLocal()
            user = await db.get(User, "user-a")
            user.name = "concurrent profile save"
        await mark("user-a")
        with fence.account("user-a"), pytest.raises(fence.AccountDeleting):
            await db.commit()
        await db.close()
        assert (await names())["user-a"] == "A"
    database(scenario)


def test_operator_work_is_lifted_and_reads_never_need_a_fence(database):
    async def scenario():
        await mark("user-a")
        token = fence._state.set(fence.STRICT)
        try:
            assert set(await names()) == {"user-a", "user-b"}, "reading is always allowed"
        finally:
            fence._state.reset(token)
        with fence.lifted():
            async with session.SessionLocal() as db:
                await db.execute(text("DELETE FROM users WHERE id = 'user-a'"))
                await db.commit()
        assert set(await names()) == {"user-b"}
    database(scenario)


def test_tasks_inherit_the_fence_of_the_code_that_started_them(database):
    async def scenario():
        await mark("user-a")

        async def write():
            async with session.SessionLocal() as db:
                await db.execute(update(User).where(User.id == "user-a").values(name="from a task"))
                await db.commit()
        with fence.account("user-a"):
            task = asyncio.create_task(write())
        with pytest.raises(fence.AccountDeleting):
            await task
        token = fence._state.set(fence.STRICT)
        try:
            unscoped = asyncio.create_task(write())
        finally:
            fence._state.reset(token)
        with pytest.raises(fence.UnfencedWrite):
            await unscoped
    database(scenario)


def test_a_nested_fenced_transaction_and_a_transaction_across_a_provider_call_are_caught(database):
    async def scenario():
        tokens = fence.enter_request()
        try:
            fence.bind_account("user-a")
            outer = session.SessionLocal()
            await outer.execute(select(User.id))
            with pytest.raises(fence.FenceViolation, match="transaction_during_provider_call"):
                fence.assert_no_open_transaction("chat graph")
            with pytest.raises(fence.FenceViolation, match="nested_transaction"):
                inner = session.SessionLocal()
                await inner.execute(select(User.id))
            await inner.close()
            await outer.commit()
            await outer.close()
            fence.assert_no_open_transaction("chat graph")       # nothing open now

            async def sibling():
                async with session.SessionLocal() as db:
                    await db.execute(select(User.id))
                    started.set()
                    await finish.wait()
            started, finish = asyncio.Event(), asyncio.Event()
            other = asyncio.create_task(sibling())
            await started.wait()
            fence.assert_no_open_transaction("chat graph")       # another task's short transaction is its own
            finish.set()
            await other
        finally:
            fence.leave_request(tokens)
    database(scenario)


def test_the_app_starts_and_serves_under_the_production_default(local_client, fake_models, monkeypatch):
    """Migrations, startup pruning, conversation adoption and a remembered chat turn, with nothing lifted
    unless the code lifts it itself."""
    monkeypatch.setattr(fence, "DEFAULT", fence.STRICT)
    with local_client() as client:
        reply = client.post("/chat", json={"persona": "friend", "message": "Hello", "conversation_id": "strict"})
        assert reply.status_code == 200, reply.text
        assert reply.json()["context_generation"] == 1
        assert client.put("/profile", json={"preferred_name": "Asha", "age": 30}).status_code == 200


def test_every_application_table_is_guarded():
    assert fence.guarded_tables() == frozenset(Base.metadata.tables)
    assert fence.written_tables("INSERT INTO saved_memories (id) VALUES (?)") == {"saved_memories"}
    assert fence.written_tables('UPDATE "users" SET name = ?') == {"users"}
    assert fence.written_tables("DELETE FROM chat_group_messages WHERE 1") == {"chat_group_messages"}
    assert fence.written_tables("SELECT * FROM users FOR UPDATE") == frozenset()
    assert fence.written_tables("INSERT INTO checkpoints VALUES (1)") == frozenset(), "the saver's own tables"
    assert fence.written_tables("INSERT INTO usage_events (x) VALUES (1) ON CONFLICT DO UPDATE SET x = 2") == {"usage_events"}
