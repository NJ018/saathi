"""Relax Together on a real PostgreSQL: migrations, one open session per account, and concurrent actions.

Not part of the normal run. Point it at a disposable database whose name contains "test", as for
tests/smoke_postgres.py (same fixture, same rules: a schema of its own per test, never another database):

    SAATHI_TEST_POSTGRES_URL='postgresql+psycopg://user@/saathi_test?host=/path/to/socket&port=55437' \
        python -m pytest tests/smoke_postgres_relax.py

The requests run at once on one event loop, each with its own connection, so PostgreSQL's constraints and
row versions decide who wins, as they would across server workers.
"""
import asyncio
from collections import Counter
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.errors import AppError
from app.db import migrate, session
from app.db.models import RelaxSession, utcnow
from app.schemas.relax import ActionIn, SessionCreate
from app.services import relax as service
from tests.smoke_postgres import on_postgres  # noqa: F401  (the fixture)


def user() -> str:
    return f"smoke-{uuid4().hex[:8]}"


async def create(user_id: str, activity: str = "focus", request_id: str | None = None, **fields):
    async with session.SessionLocal() as db:
        return await service.create(db, user_id, SessionCreate(request_id=request_id or f"req-{uuid4().hex[:12]}",
                                                                activity=activity, **fields))


async def act(user_id: str, session_id: str, action: str, version: int):
    async with session.SessionLocal() as db:
        return await service.act(db, user_id, session_id, ActionIn(type=action, version=version))


async def outcome(call):
    try:
        return await call
    except AppError as error:
        return error.code


async def count(**where) -> int:
    async with session.SessionLocal() as db:
        statement = select(func.count()).select_from(RelaxSession)
        for key, value in where.items():
            statement = statement.where(getattr(RelaxSession, key) == value)
        return await db.scalar(statement)


def test_the_relax_tables_migrate_and_downgrade(on_postgres):
    async def scenario(engine):
        from sqlalchemy import inspect
        from alembic import command

        async def table_names():
            async with engine.connect() as connection:
                return await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))

        await migrate.migrate_database()
        assert {"relax_sessions", "relax_stories"} <= await table_names()
        assert await migrate.current_revision() == "0009_auth_session_details"
        async with engine.begin() as connection:
            await connection.run_sync(lambda sync: command.downgrade(migrate.alembic_config(sync), "0004_group_chats"))
        after = await table_names()
        assert not {"relax_sessions", "relax_stories"} & after and "chat_groups" in after
        await migrate.migrate_database()
        assert await migrate.current_revision() == "0009_auth_session_details"

    on_postgres(scenario, migrated=False)


def test_simultaneous_creates_leave_exactly_one_open_session(on_postgres):
    async def scenario(engine):
        user_id = user()
        results = await asyncio.gather(*(outcome(create(user_id, activity)) for activity in
                                         ("focus", "breathing", "study", "gratitude", "ambient", "quiet") * 2))
        made = [item for item in results if not isinstance(item, str)]
        assert len(made) == 1 and Counter(item for item in results if isinstance(item, str)) == {"session_open": 11}
        assert await count(user_id=user_id) == 1 and await count(user_id=user_id, open_slot=1) == 1

    on_postgres(scenario)


def test_a_repeated_create_in_flight_makes_one_session(on_postgres):
    async def scenario(engine):
        user_id = user()
        results = await asyncio.gather(*(outcome(create(user_id, request_id="req-same-12345")) for _ in range(8)))
        ids = {item.id for item in results if not isinstance(item, str)}
        assert len(ids) == 1 and await count(user_id=user_id) == 1

    on_postgres(scenario)


def test_accounts_do_not_share_the_open_slot(on_postgres):
    async def scenario(engine):
        users = [user() for _ in range(5)]
        results = await asyncio.gather(*(create(user_id) for user_id in users))
        assert len({item.id for item in results}) == 5 and await count(open_slot=1) == 5

    on_postgres(scenario)


def test_concurrent_actions_apply_once_and_the_rest_get_the_latest(on_postgres):
    async def scenario(engine):
        user_id = user()
        made = await create(user_id, "focus", start=True)
        results = await asyncio.gather(*(outcome(act(user_id, made.id, action, made.version))
                                         for action in ("pause", "end", "restart", "pause", "end", "restart")))
        applied = [item for item in results if not isinstance(item, str)]
        refused = [item for item in results if isinstance(item, str)]
        assert applied and set(refused) <= {"version_conflict"}
        async with session.SessionLocal() as db:
            row = await db.get(RelaxSession, made.id)
        # Every change came from version 1, so exactly one of them was saved.
        assert row.version == 2 and len({item.version for item in applied}) <= 2

    on_postgres(scenario)


def test_concurrent_completions_record_one_completion(on_postgres, monkeypatch):
    async def scenario(engine):
        user_id = user()
        made = await create(user_id, "breathing", config={"minutes": 1}, start=True)
        later = utcnow() + timedelta(seconds=61)
        monkeypatch.setattr(service, "utcnow", lambda: later)
        results = await asyncio.gather(*(outcome(act(user_id, made.id, "complete", made.version)) for _ in range(6)))
        assert all(not isinstance(item, str) or item == "version_conflict" for item in results)
        async with session.SessionLocal() as db:
            row = await db.get(RelaxSession, made.id)
        assert row.status == "completed" and row.open_slot is None and row.version == 2
        assert await count(user_id=user_id) == 1

    on_postgres(scenario)


def test_reading_an_expired_session_from_many_tabs_closes_it_once(on_postgres, monkeypatch):
    async def scenario(engine):
        user_id = user()
        made = await create(user_id, "focus", config={"minutes": 5}, start=True)
        later = utcnow() + timedelta(hours=3)
        monkeypatch.setattr(service, "utcnow", lambda: later)

        async def read():
            async with session.SessionLocal() as db:
                return await service.read(db, user_id, made.id)

        results = await asyncio.gather(*(read() for _ in range(6)))
        assert {(item.status, item.finished) for item in results} == {("completed", "away")}
        async with session.SessionLocal() as db:
            row = await db.get(RelaxSession, made.id)
        assert row.version == 2 and row.open_slot is None

    on_postgres(scenario)


@pytest.mark.parametrize("first", ["end", "complete"])
def test_a_new_session_can_follow_a_finished_one_at_once(on_postgres, monkeypatch, first):
    async def scenario(engine):
        user_id = user()
        made = await create(user_id, "breathing", config={"minutes": 1}, start=True)
        if first == "complete":
            later = utcnow() + timedelta(seconds=61)
            monkeypatch.setattr(service, "utcnow", lambda: later)
        await act(user_id, made.id, first, made.version)
        follow = await create(user_id, "focus")
        assert follow.status == "ready" and await count(user_id=user_id, open_slot=1) == 1

    on_postgres(scenario)


def test_one_story_request_sent_at_once_writes_one_story_and_reserves_once(on_postgres, monkeypatch):
    """Same request ID from several tabs at once: one pending row wins the unique constraint, the model is
    asked once (writer and reviewer), and every other request is a replay or "still being written"."""
    import json

    from langchain_core.messages import AIMessage

    from app import llm
    from app.db.models import RelaxStory
    from app.repositories import usage as usage_repository
    from app.schemas.relax import StoryCreate
    from app.services import relax_stories, usage

    asked = []
    sentence = "The little boat rocked gently on the calm water while the stars came out one by one over the sleeping hills."
    paragraphs = [" ".join([sentence] * 3)] * 5

    class Slow:
        def __init__(self, answer):
            self.answer = answer

        async def ainvoke(self, messages):
            asked.append(self.answer[:6])
            await asyncio.sleep(0.2)
            llm._count_request(None)
            return AIMessage(self.answer, usage_metadata={"input_tokens": 10, "output_tokens": 10, "total_tokens": 20})

    monkeypatch.setattr(llm, "story_model", lambda: Slow(json.dumps({"title": "The Boat and the Stars", "paragraphs": paragraphs})))
    monkeypatch.setattr(llm, "story_guard_model", lambda: Slow("ACCEPT"))

    async def scenario(engine):
        user_id = user()
        body = StoryCreate(request_id="story-once", theme="sea", length="short", language="english")

        async def write():
            async with session.SessionLocal() as db:
                return await relax_stories.generate(db, user_id, body)

        results = await asyncio.gather(*(outcome(write()) for _ in range(5)))
        fresh = [item for item in results if not isinstance(item, str) and not item.replayed]
        assert len(fresh) == 1 and fresh[0].status == "accepted"
        assert all(item == "story_in_progress" or (not isinstance(item, str) and item.status == "accepted")
                   for item in results)
        assert sorted(asked) == ["ACCEPT", '{"titl'], "one writer request and one review"
        async with session.SessionLocal() as db:
            rows = (await db.scalars(select(RelaxStory).where(RelaxStory.user_id == user_id))).all()
            used = await usage_repository.quantities(db, user_id, usage.usage_day())
        assert [(row.request_id, row.status) for row in rows] == [("story-once", "accepted")]
        assert used == {("saathi", "relax_stories"): 1, ("saathi", "relax_story_attempts"): 1, ("groq", "chat_turns"): 1,
                        ("groq", "chat_tokens"): 40}
        replay = await write()
        assert replay.replayed and replay.story.id == fresh[0].story.id and len(asked) == 2

    on_postgres(scenario)


def test_many_story_requests_at_once_never_pass_the_attempt_limit(on_postgres, monkeypatch):
    """Twelve different requests at once from one account, against a writer that always times out: the
    attempt allowance (10) lets exactly ten reach the writer, and none of them is handed back."""
    from app import llm
    from app.config import settings
    from app.repositories import usage as usage_repository
    from app.schemas.relax import StoryCreate
    from app.services import relax_stories, usage

    asked = []

    class Timeout:
        async def ainvoke(self, messages):
            asked.append(1)
            await asyncio.sleep(0.1)
            llm._count_request(None)
            raise TimeoutError("slow")

    monkeypatch.setattr(llm, "story_model", lambda: Timeout())
    monkeypatch.setattr(settings, "relax_story_daily_attempts", 10)
    monkeypatch.setattr(settings, "relax_story_daily_limit", 20)

    async def scenario(engine):
        user_id = user()

        async def write(number):
            async with session.SessionLocal() as db:
                body = StoryCreate(request_id=f"story-many-{number:02}", theme="moon", length="short", language="english")
                return await relax_stories.generate(db, user_id, body)

        results = await asyncio.gather(*(outcome(write(number)) for number in range(12)))
        assert Counter("limit" if item == "usage_limit_reached" else item.status for item in results) == \
            {"rejected": 10, "limit": 2}
        assert len(asked) == 10
        async with session.SessionLocal() as db:
            used = await usage_repository.quantities(db, user_id, usage.usage_day())
        assert used[("saathi", "relax_story_attempts")] == 10 and used[("groq", "chat_turns")] == 10
        assert used.get(("saathi", "relax_stories"), 0) == 0

    on_postgres(scenario)


def test_startup_clean_up_removes_expired_stories_and_old_records_only(on_postgres, monkeypatch):
    from app.config import settings
    from app.db.models import RelaxStory

    async def scenario(engine):
        user_id = user()
        now = utcnow()
        old = await create(user_id, "breathing", config={"minutes": 1}, start=True)
        await act(user_id, old.id, "end", old.version)
        recent = await create(user_id, "breathing", config={"minutes": 1}, start=True)
        await act(user_id, recent.id, "end", recent.version)
        still_open = await create(user_id, "focus", config={"minutes": 5}, start=True)
        async with session.SessionLocal() as db:
            row = await db.get(RelaxSession, old.id)
            row.completed_at = now - timedelta(days=settings.relax_history_days + 1)
            db.add_all([
                RelaxStory(id=str(uuid4()), user_id=user_id, status="accepted", language="english", theme="sea", ages="all",
                           request_id="expired", title="Gone", paragraphs=["x"], created_at=now - timedelta(days=31),
                           expires_at=now - timedelta(days=1)),
                RelaxStory(id=str(uuid4()), user_id=user_id, status="pending", language="english", theme="sea", ages="all",
                           request_id="stuck", created_at=now - timedelta(minutes=30), expires_at=now + timedelta(minutes=1)),
                RelaxStory(id=str(uuid4()), user_id=user_id, status="accepted", language="english", theme="sea", ages="all",
                           request_id="kept", title="Kept", paragraphs=["x"], created_at=now, expires_at=now + timedelta(days=30)),
            ])
            await db.commit()
        async with session.SessionLocal() as db:
            assert await service.prune_expired(db) == (1, 2)
            kept = (await db.scalars(select(RelaxStory.request_id).where(RelaxStory.user_id == user_id))).all()
            sessions = set((await db.scalars(select(RelaxSession.id).where(RelaxSession.user_id == user_id))).all())
        assert kept == ["kept"]
        assert sessions == {recent.id, still_open.id}

    on_postgres(scenario)
