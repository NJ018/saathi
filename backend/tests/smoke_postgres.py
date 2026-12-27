"""Group Chats on a real PostgreSQL: migrations, presets, room limits, leases, fencing and concurrency.

Not part of the normal test run, which uses SQLite. Point it at a disposable database whose name contains
"test", then run it by path:

    SAATHI_TEST_POSTGRES_URL='postgresql+psycopg://user@/saathi_test?host=/path/to/socket&port=55437' \
        python -m pytest tests/smoke_postgres.py

It never falls back to another database. Each test works in a schema of its own (`smoke_<random>`), which
it creates, migrates and drops, so tables outside it are never read or changed. The requests run at once
on one event loop with a connection each, so PostgreSQL's row locks decide who wins, as they would across
server workers.
"""
import asyncio
import os
from collections import Counter
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings
from app.core.errors import AppError
from app.db import migrate, session
from app.db.models import Base, ChatGroup, ChatGroupMessage, User, utcnow
from app.repositories import groups as repository
from app.schemas.groups import ClearIn, GroupCreate, MessageIn
from app.services import group_chat, groups

URL = os.environ.get("SAATHI_TEST_POSTGRES_URL", "")
GROUP_TABLES = {"chat_groups", "chat_group_members", "chat_group_messages", "chat_group_images", "chat_group_memories"}
RELAX_TABLES = {"relax_sessions", "relax_stories"}       # newer than 0004, so a downgrade to 0003 drops them too
DIARY_TABLES = {"diary_entries", "diary_settings"}       # 0006, likewise
MOOD_TABLES = {"mood_checkins", "mood_settings"}         # 0007, likewise
MEMORY_TABLES = {"memory_settings"}                       # 0008, likewise
DELETION_TABLES = {"conversation_threads", "account_deletions"}   # 0010 and 0011, likewise


def disposable_url() -> str:
    """The configured test database, after checking it is one."""
    if not URL:
        pytest.fail("Set SAATHI_TEST_POSTGRES_URL to a disposable PostgreSQL database (see this file's docstring).")
    url = make_url(URL)
    if url.get_backend_name() != "postgresql" or url.get_driver_name() != "psycopg":
        pytest.fail("SAATHI_TEST_POSTGRES_URL must use postgresql+psycopg://")
    if "test" not in (url.database or ""):
        pytest.fail("Refusing to run: the database name in SAATHI_TEST_POSTGRES_URL must contain 'test'.")
    return URL


@pytest.fixture
def on_postgres(monkeypatch):
    """Run a coroutine against a new, migrated schema in the test database, as the app's database."""
    url = disposable_url()

    def run(scenario, *, migrated=True):
        async def wrapped():
            schema = f"smoke_{uuid4().hex[:12]}"
            admin = create_async_engine(url)
            async with admin.begin() as connection:
                await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            engine = create_async_engine(url, connect_args={"options": f"-csearch_path={schema}"}, pool_size=12)
            monkeypatch.setattr(session, "engine", engine)
            monkeypatch.setattr(session, "SessionLocal", async_sessionmaker(engine, expire_on_commit=False))
            try:
                assert engine.dialect.name == "postgresql"
                if migrated:
                    await migrate.migrate_database()
                return await scenario(engine)
            finally:
                # A failed gather leaves its other requests running. Let them finish before the engine goes, or
                # their connections are dropped open and the next test trips over the warning.
                await asyncio.gather(*(asyncio.all_tasks() - {asyncio.current_task()}), return_exceptions=True)
                await engine.dispose()
                async with admin.begin() as connection:
                    await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
                await admin.dispose()

        return asyncio.run(wrapped())

    return run


# --- Helpers -------------------------------------------------------------------------------------

async def account() -> str:
    """A new adult account with its four preset rooms."""
    user_id = f"smoke-{uuid4().hex[:8]}"
    async with session.SessionLocal() as db:
        db.add(User(id=user_id, name="Asha", is_adult=True, age=30, preferred_language="english"))
        await db.commit()
        await groups.list_groups(db, user_id)
    return user_id


async def make_group(user_id: str, name: str = "Home"):
    async with session.SessionLocal() as db:
        return await groups.create_group(db, user_id, GroupCreate(name=name, members=["maa", "papa"],
                                                                  request_id=f"req-{uuid4().hex[:12]}"))


async def start(user_id: str, group_id: str, words: str, turn_id: str | None = None):
    """group_chat.start, returning the error instead of raising it, so outcomes can be counted."""
    async with session.SessionLocal() as db:
        group = await groups.read_group(db, user_id, group_id)
    try:
        return await group_chat.start(user_id, group_id, MessageIn(
            text=words, turn_id=turn_id or f"turn-{uuid4().hex[:12]}", epoch=group.epoch, base_seq=group.last_seq))
    except AppError as error:
        return error


def outcome(result) -> str:
    return "started" if isinstance(result, group_chat.Started) else result.code


async def release_leases(user_id: str) -> None:
    async with session.SessionLocal() as db:
        await db.execute(update(ChatGroup).where(ChatGroup.user_id == user_id)
                         .values(active_turn=None, active_attempt=None, active_until=None))
        await db.commit()


async def user_messages(group_id: str) -> list[ChatGroupMessage]:
    async with session.SessionLocal() as db:
        return list(await db.scalars(select(ChatGroupMessage).where(ChatGroupMessage.group_id == group_id,
                                                                    ChatGroupMessage.sender == "user")))


def replies(*speakers: str) -> dict:
    return {"replies": [{"speaker": key, "text": f"{key} says hello."} for key in speakers], "crisis": False}


# --- Migrations ----------------------------------------------------------------------------------

def test_the_migrations_go_up_down_and_up_again_matching_the_models(on_postgres):
    async def scenario(engine):
        async def schema():
            async with engine.connect() as connection:
                tables = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
                differences = await connection.run_sync(lambda conn: compare_metadata(
                    MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata))
            return tables, differences, await migrate.current_revision()

        await migrate.migrate_database()
        await migrate.migrate_database()          # again at head: nothing to do
        tables, differences, revision = await schema()
        assert revision == migrate.head_revision() == "0012_deployment_ledger"
        assert differences == [] and GROUP_TABLES <= tables

        async with engine.begin() as connection:
            await connection.run_sync(lambda sync: command.downgrade(migrate.alembic_config(sync), "0003_game_matches"))
        after, _, revision = await schema()
        later = GROUP_TABLES | RELAX_TABLES | DIARY_TABLES | MOOD_TABLES | MEMORY_TABLES | DELETION_TABLES | {"deployment_ledger"}
        assert revision == "0003_game_matches" and not later & after
        assert tables - later <= after

        await migrate.migrate_database()
        tables, differences, revision = await schema()
        assert revision == "0012_deployment_ledger" and differences == [] and GROUP_TABLES <= tables

    on_postgres(scenario, migrated=False)


# --- Rooms ---------------------------------------------------------------------------------------

def test_first_visits_at_once_make_the_presets_once_and_one_request_id_makes_one_room(on_postgres):
    async def scenario(engine):
        for index in range(5):
            user_id = f"smoke-{uuid4().hex[:8]}"
            async with session.SessionLocal() as db:
                db.add(User(id=user_id, name="Asha", is_adult=True, age=30, preferred_language="english"))
                await db.commit()

            async def visit():
                async with session.SessionLocal() as db:
                    return len(await groups.list_groups(db, user_id))

            assert await asyncio.gather(*(visit() for _ in range(4))) == [4, 4, 4, 4]

            async def create():
                async with session.SessionLocal() as db:
                    made = await groups.create_group(db, user_id, GroupCreate(
                        name="Same", members=["maa", "papa"], request_id=f"same-{index:04d}"))
                    return made.id, made.replayed

            made = await asyncio.gather(*(create() for _ in range(5)))
            assert len({room for room, _ in made}) == 1 and [replayed for _, replayed in made].count(False) == 1
            async with session.SessionLocal() as db:
                assert await repository.count_active(db, user_id) == 5

    on_postgres(scenario)


def test_creations_at_once_cannot_pass_the_room_limit(on_postgres, monkeypatch):
    monkeypatch.setattr(settings, "group_chat_max_groups", 6)

    async def scenario(engine):
        for index in range(5):
            user_id = await account()               # four presets

            async def create(number):
                async with session.SessionLocal() as db:
                    try:
                        await groups.create_group(db, user_id, GroupCreate(
                            name=f"Group {number}", members=["maa", "papa"], request_id=f"parallel-{index}-{number:04d}"))
                        return "made"
                    except AppError as error:
                        return error.code

            found = Counter(await asyncio.gather(*(create(number) for number in range(6))))
            async with session.SessionLocal() as db:
                active = await repository.count_active(db, user_id)
            assert found == Counter({"made": 2, "group_limit": 4}) and active == 6, (index, found, active)

    on_postgres(scenario)


# --- Generations ---------------------------------------------------------------------------------

def test_messages_at_once_to_one_room_get_one_lease_and_one_stored_message(on_postgres):
    async def scenario(engine):
        user_id = await account()
        group = await make_group(user_id)
        for index in range(10):
            found = Counter(outcome(item) for item in await asyncio.gather(
                *(start(user_id, group.id, f"Hello {index}-{number}") for number in range(6))))
            assert found == Counter({"started": 1, "turn_in_progress": 5}), (index, found)
            await release_leases(user_id)
        assert len(await user_messages(group.id)) == 10

    on_postgres(scenario)


def test_the_same_turn_sent_at_once_takes_one_lease_and_one_row(on_postgres):
    async def scenario(engine):
        user_id = await account()
        group = await make_group(user_id)
        for index in range(10):
            turn_id = f"turn-{uuid4().hex[:12]}"
            found = Counter(outcome(item) for item in await asyncio.gather(
                *(start(user_id, group.id, f"Same {index}", turn_id) for _ in range(4))))
            assert found == Counter({"started": 1, "turn_in_progress": 3}), (index, found)
            await release_leases(user_id)
        stored = await user_messages(group.id)
        assert len(stored) == 10 and max(Counter(row.turn_id for row in stored).values()) == 1

    on_postgres(scenario)


def test_an_account_writes_in_at_most_two_rooms_at_once(on_postgres):
    async def scenario(engine):
        user_id = await account()
        rooms = [await make_group(user_id, f"Room {number}") for number in range(5)]
        allowed = settings.group_chat_generations_per_account
        for index in range(10):
            found = Counter(outcome(item) for item in await asyncio.gather(
                *(start(user_id, room.id, f"Hi {index}") for room in rooms)))
            async with session.SessionLocal() as db:
                held = await repository.leases_held(db, user_id, utcnow())
            assert found == Counter({"started": allowed, "too_many_generations": 5 - allowed}), (index, found)
            assert held == allowed
            await release_leases(user_id)

    on_postgres(scenario)


def test_only_the_attempt_holding_the_lease_can_save(on_postgres):
    async def scenario(engine):
        user_id = await account()
        group = await make_group(user_id)
        turn_id = f"turn-{uuid4().hex[:12]}"
        first = await start(user_id, group.id, "Kaise ho sab?", turn_id)
        async with session.SessionLocal() as db:        # the first attempt's lease runs out
            await db.execute(update(ChatGroup).where(ChatGroup.id == group.id)
                             .values(active_until=utcnow() - timedelta(seconds=1)))
            await db.commit()
        second = await start(user_id, group.id, "Kaise ho sab?", turn_id)
        assert outcome(first) == outcome(second) == "started" and first.attempt != second.attempt
        assert await group_chat.save(user_id, first, replies("maa")) is None, "a replaced attempt saves nothing"
        saved = await group_chat.save(user_id, second, replies("maa", "papa"))
        stored = await user_messages(group.id)
        assert saved is not None and len(saved.messages) == 3
        assert [(row.status, row.attempt) for row in stored] == [("answered", second.attempt)]

        # Two saves of one attempt at once: the conditional UPDATE lets one through.
        third = await start(user_id, group.id, "Aur batao")
        both = await asyncio.gather(group_chat.save(user_id, third, replies("maa")),
                                    group_chat.save(user_id, third, replies("papa")))
        assert both.count(None) == 1

        # A clear while the companions are writing: nothing is saved.
        fourth = await start(user_id, group.id, "Ek aur baat")
        async with session.SessionLocal() as db:
            await groups.clear(db, user_id, group.id, ClearIn(conversation=True))
        assert await group_chat.save(user_id, fourth, replies("maa")) is None

    on_postgres(scenario)


def test_mixed_requests_at_once_never_deadlock(on_postgres):
    """Starts, saves, creations and clears for one account together. Any error but the app's own refusals
    (a deadlock, a lock timeout, a unique violation that escaped) fails the test."""
    async def scenario(engine):
        user_id = await account()
        rooms = [await make_group(user_id, f"Mixed {number}") for number in range(4)]
        for index in range(10):
            started = [item for item in await asyncio.gather(*(start(user_id, room.id, f"Round {index}") for room in rooms))
                       if isinstance(item, group_chat.Started)]

            async def create():
                async with session.SessionLocal() as db:
                    try:
                        await groups.create_group(db, user_id, GroupCreate(
                            name=f"Extra {index}", members=["maa", "papa"], request_id=f"mixed-{index:04d}"))
                    except AppError:
                        pass

            async def clear_last():
                async with session.SessionLocal() as db:
                    await groups.clear(db, user_id, rooms[-1].id, ClearIn(conversation=True))

            found = await asyncio.gather(*(group_chat.save(user_id, item, replies("maa")) for item in started),
                                         *(start(user_id, room.id, f"Again {index}") for room in rooms),
                                         create(), clear_last(), return_exceptions=True)
            errors = [item for item in found if isinstance(item, BaseException) and not isinstance(item, AppError)]
            assert errors == [], (index, [f"{type(item).__name__}: {item}" for item in errors])
            await release_leases(user_id)

    on_postgres(scenario)
