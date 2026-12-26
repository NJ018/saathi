"""Settings and privacy on a real PostgreSQL: the 0009 migration over existing sessions (up, down and up again,
against the models), profile saves from the same version arriving at once, a single-use confirmation claimed
by many requests at once, and the conversation export reading the PostgreSQL checkpoint saver's tables by exact
account prefix. Every account and message is synthetic.

Not part of the normal run. Point it at a disposable database whose name contains "test", as for
tests/smoke_postgres.py (same fixture, same rules: a schema of its own per test, never another database):

    SAATHI_TEST_POSTGRES_URL='postgresql+psycopg://user@/saathi_test?host=/path/to/socket&port=55437' \\
        python -m pytest tests/smoke_postgres_settings.py
"""
import asyncio
from datetime import timedelta
from uuid import uuid4

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url

from app.api.auth import Account
from app.api.profile import Profile, ProfileUpdate, save_profile
from app.core.errors import AppError
from app.db import migrate, session
from app.db.models import AuthSession, Base, User, utcnow
from app.graph.builder import build_graph
from app.repositories import sessions as repository
from app.services import account_export
from tests.smoke_postgres import disposable_url, on_postgres  # noqa: F401  (the fixture)

NEW_COLUMNS = {"created_at", "last_seen_at", "client_label", "recent_auth_at", "recent_auth_purpose"}


def account_id() -> str:
    return f"supabase:{uuid4()}"


def test_0009_keeps_existing_sessions_matches_the_models_and_downgrades(on_postgres):
    async def scenario(engine):
        async def schema():
            async with engine.connect() as connection:
                return await connection.run_sync(lambda conn: (
                    {column["name"] for column in inspect(conn).get_columns("auth_sessions")},
                    {index["name"] for index in inspect(conn).get_indexes("auth_sessions")},
                    compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)))

        async with engine.begin() as connection:
            await connection.run_sync(lambda sync: command.upgrade(migrate.alembic_config(sync), "0008_memory_lane"))
            await connection.execute(text(
                "INSERT INTO auth_sessions (token_hash, user_id, email, expires_at) VALUES "
                "(:hash, 'supabase:old-session', 'old@example.test', now() + interval '10 days')"), {"hash": "a" * 64})
        await migrate.migrate_database()
        columns, indexes, differences = await schema()
        assert NEW_COLUMNS <= columns and "ix_auth_sessions_user_id" in indexes and differences == []
        assert await migrate.current_revision() == migrate.head_revision() == "0009_auth_session_details"
        async with engine.connect() as connection:
            row = (await connection.execute(text(
                "SELECT user_id, created_at, last_seen_at, client_label, recent_auth_at, recent_auth_purpose FROM auth_sessions"))).one()
        assert tuple(row) == ("supabase:old-session", None, None, None, None, None), "nothing is invented for old sessions"

        async with engine.begin() as connection:
            await connection.run_sync(lambda sync: command.downgrade(migrate.alembic_config(sync), "0008_memory_lane"))
        columns, indexes, _ = await schema()
        assert not NEW_COLUMNS & columns and "ix_auth_sessions_user_id" not in indexes
        async with engine.connect() as connection:
            assert (await connection.execute(text("SELECT count(*) FROM auth_sessions"))).scalar() == 1
        await migrate.migrate_database()
        columns, indexes, differences = await schema()
        assert NEW_COLUMNS <= columns and differences == []

    on_postgres(scenario, migrated=False)


def test_of_profile_saves_from_the_same_version_at_once_exactly_one_wins(on_postgres):
    async def scenario(engine):
        user_id = account_id()
        async with session.SessionLocal() as db:
            db.add(User(id=user_id, name="Asha", is_adult=True, age=30, preferred_language="english", hindi_address="neutral"))
            await db.commit()
        read = Profile(preferred_name="Asha", age=30, gender=None, preferred_language="english", hindi_address="neutral")
        account = Account(id=user_id, email="asha@example.test")

        async def save(name):
            body = ProfileUpdate(preferred_name=name, age=30, gender=None, preferred_language="english",
                                 hindi_address="neutral", expected=read)
            try:
                return (await save_profile(body, account)).preferred_name
            except AppError as error:
                assert error.code == "profile_changed" and error.extra["current"]["preferred_name"] != "Asha"
                return "refused"

        for round_ in range(5):
            names = [f"Name {round_}-{index}" for index in range(8)]
            results = await asyncio.gather(*(save(name) for name in names))
            winners = [result for result in results if result != "refused"]
            assert len(winners) == 1, results
            async with session.SessionLocal() as db:
                assert (await db.get(User, user_id)).name == winners[0]
                (await db.get(User, user_id)).name = "Asha"
                await db.commit()

    on_postgres(scenario)


def test_a_single_use_confirmation_claimed_at_once_is_used_exactly_once(on_postgres):
    async def scenario(engine):
        user_id, token_hash, now = account_id(), uuid4().hex * 2, utcnow()
        async with session.SessionLocal() as db:
            db.add(AuthSession(token_hash=token_hash, user_id=user_id, email="asha@example.test",
                               expires_at=now + timedelta(days=1), created_at=now, last_seen_at=now))
            await db.commit()

        async def claim():
            async with session.SessionLocal() as db:
                used = await repository.consume(db, token_hash, user_id, "delete_account", utcnow() - timedelta(minutes=10))
                await db.commit()
                return used

        for _ in range(5):
            async with session.SessionLocal() as db:
                assert await repository.grant(db, token_hash, user_id, "delete_account", utcnow())
                await db.commit()
            assert sorted(await asyncio.gather(*(claim() for _ in range(12)))) == [False] * 11 + [True]
            async with session.SessionLocal() as db:
                row = await db.get(AuthSession, token_hash)
                assert (row.recent_auth_at, row.recent_auth_purpose) == (None, None)
        # Another account's session can't be granted or used through this one's.
        async with session.SessionLocal() as db:
            assert not await repository.grant(db, token_hash, account_id(), "export", utcnow())

    on_postgres(scenario)


def test_the_conversation_export_reads_only_this_accounts_threads_from_the_postgres_saver(on_postgres):
    async def scenario(engine):
        async with engine.connect() as connection:
            schema = (await connection.execute(text("SELECT current_schema()"))).scalar()
        url = make_url(disposable_url()).set(drivername="postgresql")
        conninfo = url.update_query_dict({"options": f"-csearch_path={schema}"}).render_as_string(hide_password=False)
        async with AsyncPostgresSaver.from_conn_string(conninfo) as saver:
            await saver.setup()
            graph = build_graph(checkpointer=saver)
            mine = account_id()
            near = f"{mine}x"            # starts with the same characters, but is another account
            async with session.SessionLocal() as db:
                db.add_all([User(id=mine, name="Asha", is_adult=False, age=16, preferred_language="english"),
                            User(id=near, name="Ravi", is_adult=True, age=30, preferred_language="english")])
                await db.commit()

            async def say(thread_id, user_text):
                await graph.aupdate_state({"configurable": {"thread_id": thread_id}},
                                          {"messages": [HumanMessage(user_text), AIMessage(f"Reply to {user_text}")]}, as_node="finalize")

            await say(f"{mine}:friend", "Mine with Aarav")
            await say(f"{mine}:parent:second-chat", "Mine with Maa")
            await say(f"{mine}:partner", "Partner chat")
            await say(f"{near}:friend", "Not mine")
            await say(f"{mine}:not-a-companion", "Not mine either")   # under the prefix, but no companion's key

            async with session.SessionLocal() as db:
                page = await account_export.conversations(db, graph, mine, None)
            text_seen = [message["text"] for item in page.items for message in item["messages"]]
            assert sorted(item["history_key"] for item in page.items) == ["friend", "parent"]
            assert "Mine with Aarav" in text_seen and "Reply to Mine with Maa" in text_seen
            assert not any("Not mine" in line for line in text_seen)
            assert page.not_included == [{"reason": "adult_profile_required", "conversations": 1}]
            assert next(item for item in page.items if item["history_key"] == "parent")["conversation_id"] == "second-chat"
            async with session.SessionLocal() as db:
                assert len(await account_export.conversation_threads(db, graph, near, None)) == 1

    on_postgres(scenario)
