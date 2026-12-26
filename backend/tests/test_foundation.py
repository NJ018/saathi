"""Backend foundation: migrations, errors, request and usage limits, pagination, logging."""
import asyncio
import logging
from datetime import timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from groq import APIStatusError, APITimeoutError
from langchain_core.messages import AIMessage
from sqlalchemy import inspect, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from tests.conftest import turn_message

from app.api import auth, chat
from app.config import Settings, settings
from app.core.limits import SlidingWindowLimiter, parse_rule
from app.core.logging import JsonFormatter, account_ref
from app.core.middleware import BodySizeLimitMiddleware, BodyTooLarge
from app.core.pagination import InvalidCursor, PageParams, decode_cursor, encode_cursor, paginate
from app.db import migrate, session
from app.db.models import Base, ProviderUsage, SavedMemory, utcnow

PAYLOAD = {"persona": "friend", "message": "Exams worry me"}


def meter(client, metric):
    body = client.get("/usage").json()
    return next(item for item in body["meters"] if item["metric"] == metric)


# --- Migrations -----------------------------------------------------------------

@pytest.fixture
def temp_engine(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'migrate.db'}")
    monkeypatch.setattr(session, "engine", engine)
    yield engine


def run(coroutine):
    return asyncio.run(coroutine)


def test_fresh_database_migrates_to_head_matching_the_models(temp_engine):
    async def scenario():
        await session.init_db()
        await session.init_db()  # Re-running at head is a no-op.
        async with temp_engine.connect() as connection:
            tables = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
            differences = await connection.run_sync(lambda conn: compare_metadata(
                MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata))
        revision = await migrate.current_revision()
        await temp_engine.dispose()
        return tables, differences, revision

    tables, differences, revision = run(scenario())
    assert {"users", "auth_sessions", "usage_events", "saved_memories", "provider_usage_daily",
            "game_matches", "game_participants", "game_moves", "chat_groups", "chat_group_members",
            "chat_group_messages", "chat_group_images", "chat_group_memories", "relax_sessions", "relax_stories",
            "diary_entries", "diary_settings", "mood_checkins", "mood_settings"} <= tables
    assert differences == []
    assert revision == migrate.head_revision() == "0009_auth_session_details"


def test_pre_alembic_database_keeps_rows_and_gains_missing_columns(temp_engine):
    legacy_schema = [
        "CREATE TABLE users (id VARCHAR PRIMARY KEY, name VARCHAR NOT NULL, is_adult BOOLEAN NOT NULL, created_at DATETIME NOT NULL)",
        "CREATE TABLE usuage_events (id INTEGER PRIMARY KEY, user_id VARCHAR NOT NULL, persona VARCHAR NOT NULL, message_chars INTEGER NOT NULL, crisis BOOLEAN NOT NULL, created_at DATETIME NOT NULL)",
        "CREATE TABLE saved_memories (id VARCHAR PRIMARY KEY, user_id VARCHAR NOT NULL, persona VARCHAR NOT NULL, kind VARCHAR NOT NULL, content VARCHAR(200) NOT NULL, created_at DATETIME NOT NULL, expires_at DATETIME NOT NULL)",
        "INSERT INTO users VALUES ('supabase:legacy', 'Asha', 1, '2026-12-01 10:00:00')",
        "INSERT INTO usuage_events VALUES (7, 'supabase:legacy', 'friend', 12, 0, '2026-12-01 10:00:00')",
        "INSERT INTO saved_memories VALUES ('m1', 'supabase:legacy', 'friend', 'goal', 'learn guitar', '2026-12-01 10:00:00', '2027-03-01 10:00:00')",
    ]

    async def scenario():
        async with temp_engine.begin() as connection:
            for statement in legacy_schema:
                await connection.execute(text(statement))
        await session.init_db()
        async with temp_engine.connect() as connection:
            user = (await connection.execute(text("SELECT name, age, preferred_language FROM users"))).one()
            event = (await connection.execute(text("SELECT id, persona FROM usage_events"))).one()
            memory = (await connection.execute(text("SELECT content, is_shared FROM saved_memories"))).one()
            tables = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
        revision = await migrate.current_revision()
        await temp_engine.dispose()
        return user, event, memory, tables, revision

    user, event, memory, tables, revision = run(scenario())
    assert tuple(user) == ("Asha", None, None)
    assert tuple(event) == (7, "friend")
    assert tuple(memory) == ("learn guitar", 0)
    assert "usuage_events" not in tables and {"auth_sessions", "provider_usage_daily", "game_matches", "chat_groups"} <= tables
    assert revision == "0009_auth_session_details"


def test_downgrade_drops_only_usage_counters_and_refuses_the_baseline(temp_engine):
    async def scenario():
        await session.init_db()
        async with temp_engine.begin() as connection:
            await connection.execute(text("INSERT INTO users (id, name, is_adult, created_at) VALUES ('u', 'U', 0, '2026-12-01')"))
            await connection.run_sync(lambda conn: command.downgrade(migrate.alembic_config(conn), "0002_provider_usage_daily"))
        async with temp_engine.connect() as connection:
            without_games = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
        async with temp_engine.begin() as connection:
            await connection.run_sync(lambda conn: command.downgrade(migrate.alembic_config(conn), "0001_baseline"))
        async with temp_engine.connect() as connection:
            tables = await connection.run_sync(lambda conn: set(inspect(conn).get_table_names()))
            users = (await connection.execute(text("SELECT COUNT(*) FROM users"))).scalar_one()
        with pytest.raises(RuntimeError, match="Refusing to downgrade"):
            async with temp_engine.begin() as connection:
                await connection.run_sync(lambda conn: command.downgrade(migrate.alembic_config(conn), "base"))
        revision = await migrate.current_revision()
        await temp_engine.dispose()
        return without_games, tables, users, revision

    without_games, tables, users, revision = run(scenario())
    assert not {"game_matches", "game_participants", "game_moves"} & without_games
    assert {"provider_usage_daily", "users", "saved_memories"} <= without_games
    assert "provider_usage_daily" not in tables and "users" in tables
    assert users == 1
    assert revision == "0001_baseline"


def test_startup_without_auto_migrate_refuses_an_unmigrated_schema(local_client, monkeypatch):
    monkeypatch.setattr(settings, "db_auto_migrate", False)
    with pytest.raises(RuntimeError, match="python -m app.db.migrate"):
        with local_client(user_id=None):
            pass


# --- Error envelope and request IDs ----------------------------------------------

def test_validation_errors_are_readable_and_never_echo_input(local_client, fake_models):
    private = "my private diary sentence " * 600
    with local_client() as client:
        response = client.post("/chat", json={**PAYLOAD, "message": private})
        blank = client.post("/chat", json={**PAYLOAD, "message": "   "})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_error"
    assert body["detail"] == "message: Messages can be up to 12,000 characters."
    assert body["errors"][0]["field"] == "message"
    assert "private diary" not in response.text
    assert blank.status_code == 422 and blank.json()["detail"] == "message: Write a message before sending."
    fake_models["chat"].invoke.assert_not_called()


def test_request_ids_are_returned_and_unsafe_ids_replaced(local_client):
    with local_client(user_id=None) as client:
        echoed = client.get("/health", headers={"X-Request-ID": "trace-1234567"})
        replaced = client.get("/profile", headers={"X-Request-ID": "bad id\nwith newline"})
    assert echoed.headers["x-request-id"] == "trace-1234567"
    assert replaced.status_code == 401
    assert replaced.headers["x-request-id"] != "bad id\nwith newline"
    assert replaced.json() == {"detail": "Sign in to continue.", "code": "unauthenticated",
                               "request_id": replaced.headers["x-request-id"]}


def test_unhandled_errors_return_json_with_cors_and_release_the_turn(local_client, fake_models):
    fake_models["chat"].invoke.side_effect = RuntimeError("private provider body")
    with local_client() as client:
        response = client.post("/chat", json=PAYLOAD)
        used = meter(client, "chat_turns")["used"]
    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
    assert "private provider body" not in response.text
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert used == 0


def test_groq_timeouts_map_to_504_and_failures_release_reservations(local_client, fake_models):
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    with local_client() as client:
        fake_models["chat"].invoke.side_effect = APITimeoutError(request=request)
        timeout = client.post("/chat", json=PAYLOAD)
        fake_models["chat"].invoke.side_effect = APIStatusError("body", response=httpx.Response(500, request=request), body=None)
        failure = client.post("/chat", json=PAYLOAD)
        used = meter(client, "chat_turns")["used"]
    assert timeout.status_code == 504 and timeout.json()["code"] == "provider_timeout"
    assert failure.status_code == 502 and failure.json()["code"] == "provider_error"
    assert used == 0


# --- Request size limits -----------------------------------------------------------

def test_oversized_json_and_audio_are_rejected(local_client, fake_models, monkeypatch):
    monkeypatch.setattr(settings, "max_request_bytes", 2_000)
    monkeypatch.setattr(settings, "max_audio_bytes", 100)
    transcribe = AsyncMock(return_value="hello")
    monkeypatch.setattr(chat, "transcribe", transcribe)
    with local_client() as client:
        large_json = client.post("/chat", json={**PAYLOAD, "message": "x" * 3_000})
        declared_audio = client.post("/chat/voice", data={"persona": "friend"},
                                     files={"audio": ("note.webm", b"a" * 70_000, "audio/webm")})
        read_audio = client.post("/chat/voice", data={"persona": "friend"},
                                 files={"audio": ("note.webm", b"a" * 1_000, "audio/webm")})
    assert large_json.status_code == 413 and large_json.json()["code"] == "payload_too_large"
    assert declared_audio.status_code == 413 and "voice note is too large" in declared_audio.json()["detail"]
    assert read_audio.status_code == 413
    assert large_json.headers["access-control-allow-origin"] == "http://localhost:5173"
    transcribe.assert_not_awaited()


def test_streamed_bodies_without_length_are_limited(monkeypatch):
    monkeypatch.setattr(settings, "max_request_bytes", 10)

    async def app(scope, receive, send):
        while (await receive()).get("more_body"):
            pass

    chunks = iter([{"type": "http.request", "body": b"123456", "more_body": True},
                   {"type": "http.request", "body": b"789012", "more_body": False}])

    async def receive():
        return next(chunks)

    scope = {"type": "http", "method": "POST", "headers": [(b"content-type", b"application/json")]}
    with pytest.raises(BodyTooLarge):
        asyncio.run(BodySizeLimitMiddleware(app)(scope, receive, AsyncMock()))


# --- Rate limits ------------------------------------------------------------------

def test_rate_rules_parse_and_reject_invalid_configuration():
    assert parse_rule("30/minute").limit == 30 and parse_rule("30/minute").period == 60
    assert parse_rule("off") is None and parse_rule("0/hour") is None
    with pytest.raises(ValueError):
        Settings(_env_file=None, rate_limit_chat="lots")


def test_sliding_window_limits_and_bounds_tracked_keys():
    limiter = SlidingWindowLimiter(max_keys=2)
    rule = parse_rule("2/minute")
    assert limiter.hit("a", rule, now=0) is None
    assert limiter.hit("a", rule, now=1) is None
    assert limiter.hit("a", rule, now=2) == pytest.approx(58)
    assert limiter.hit("a", rule, now=61) is None
    limiter.hit("b", rule, now=61)
    limiter.hit("c", rule, now=61)
    assert len(limiter._windows) == 2


def test_chat_profile_and_otp_rate_limits(local_client, fake_models, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_chat", "2/minute")
    monkeypatch.setattr(settings, "rate_limit_writes", "1/minute")
    monkeypatch.setattr(settings, "rate_limit_otp_email", "1/hour")
    monkeypatch.setattr(auth, "supabase_auth", AsyncMock())
    profile = {"preferred_name": "Dev", "age": 27}
    with local_client() as client:
        statuses = [client.post("/chat", json=PAYLOAD).status_code for _ in range(3)]
        limited = client.post("/chat", json=PAYLOAD)
        writes = [client.put("/profile", json=profile).status_code for _ in range(2)]
        reads = client.get("/profile").status_code
        otp = [client.post("/auth/request-code", json={"email": "a@example.com"}).status_code for _ in range(2)]
        other_email = client.post("/auth/request-code", json={"email": "b@example.com"}).status_code
    assert statuses == [200, 200, 429]
    assert limited.json()["code"] == "rate_limited" and int(limited.headers["retry-after"]) >= 1
    assert writes == [200, 429] and reads == 200
    assert otp == [200, 429] and other_email == 200


def test_rate_limits_can_be_disabled(local_client, fake_models, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_chat", "1/minute")
    monkeypatch.setattr(settings, "rate_limits_enabled", False)
    with local_client() as client:
        assert [client.post("/chat", json=PAYLOAD).status_code for _ in range(3)] == [200, 200, 200]


# --- Usage budgets ----------------------------------------------------------------

def test_daily_turn_limit_blocks_model_calls_but_never_crisis_replies(local_client, fake_models, monkeypatch):
    monkeypatch.setattr(settings, "usage_daily_chat_turns", 1)
    with local_client() as client:
        first = client.post("/chat", json=PAYLOAD)
        second = client.post("/chat", json=PAYLOAD)
        crisis = client.post("/chat", json={**PAYLOAD, "message": "I want to kill myself"})
        summary = meter(client, "chat_turns")
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["code"] == "usage_limit_reached"
    assert "today's message limit" in second.json()["detail"]
    assert int(second.headers["retry-after"]) <= 86_400
    assert crisis.status_code == 200 and crisis.json()["crisis"] is True
    assert fake_models["chat"].invoke.call_count == 1
    assert summary == {"provider": "groq", "metric": "chat_turns", "used": 1, "limit": 1, "remaining": 0}


def test_global_budget_applies_across_accounts_and_usage_is_account_scoped(
        local_client, fake_models, monkeypatch, sign_in_test_account):
    monkeypatch.setattr(settings, "usage_global_daily_chat_turns", 1)
    with local_client("first-user") as client:
        assert client.post("/chat", json=PAYLOAD).status_code == 200
        sign_in_test_account(client, "second-user")
        blocked = client.post("/chat", json=PAYLOAD)
        second_usage = meter(client, "chat_turns")["used"]
    assert blocked.status_code == 429 and "capacity" in blocked.json()["detail"]
    assert second_usage == 0


def test_token_budget_uses_provider_reported_tokens(local_client, fake_models, monkeypatch):
    reply = turn_message()
    fake_models["chat"].invoke.return_value = AIMessage(reply.content, usage_metadata={
        "input_tokens": 100, "output_tokens": 23, "total_tokens": 123})
    monkeypatch.setattr(settings, "usage_daily_chat_tokens", 100)
    with local_client() as client:
        assert client.post("/chat", json=PAYLOAD).status_code == 200
        assert meter(client, "chat_tokens")["used"] == 123
        blocked = client.post("/chat", json=PAYLOAD)
    assert blocked.status_code == 429 and blocked.json()["code"] == "usage_limit_reached"


def test_speech_budget_falls_back_to_text_and_failures_refund_characters(local_client, fake_models, monkeypatch):
    monkeypatch.setattr("app.graph.nodes.voice_decision.random.random", lambda: 0.0)
    synthesize = AsyncMock(side_effect=httpx.ReadTimeout("slow"))
    monkeypatch.setattr(chat, "synthesize", synthesize)
    with local_client() as client:
        failed = client.post("/chat", json=PAYLOAD)
        refunded = meter(client, "tts_characters")["used"]
        monkeypatch.setattr(settings, "usage_daily_tts_characters", 5)
        synthesize.reset_mock()
        over_budget = client.post("/chat", json=PAYLOAD)
    assert failed.status_code == 200 and failed.json()["audio_b64"] is None
    assert refunded == 0
    assert over_budget.status_code == 200 and over_budget.json()["audio_b64"] is None
    synthesize.assert_not_awaited()


def test_voice_note_budget_is_enforced_before_transcription(local_client, fake_models, monkeypatch):
    monkeypatch.setattr(settings, "usage_daily_voice_notes", 1)
    transcribe = AsyncMock(return_value="Hello there")
    monkeypatch.setattr(chat, "transcribe", transcribe)
    upload = {"audio": ("note.webm", b"audio", "audio/webm")}
    with local_client() as client:
        first = client.post("/chat/voice", data={"persona": "friend"}, files=upload)
        second = client.post("/chat/voice", data={"persona": "friend"}, files=upload)
    assert first.status_code == 200
    assert second.status_code == 429 and "You can still type a message" in second.json()["detail"]
    transcribe.assert_awaited_once()


def test_disabled_limits_still_record_usage(local_client, fake_models, monkeypatch):
    monkeypatch.setattr(settings, "usage_daily_chat_turns", 1)
    monkeypatch.setattr(settings, "usage_limits_enabled", False)
    with local_client() as client:
        assert [client.post("/chat", json=PAYLOAD).status_code for _ in range(2)] == [200, 200]
        assert meter(client, "chat_turns") == {"provider": "groq", "metric": "chat_turns",
                                               "used": 2, "limit": None, "remaining": None}


def test_usage_requires_sign_in_and_old_counters_are_pruned(local_client, monkeypatch):
    with local_client(user_id=None) as client:
        assert client.get("/usage").status_code == 401

        async def add_old_row():
            async with session.SessionLocal() as db:
                db.add(ProviderUsage(user_id="u", usage_date=(utcnow() - timedelta(days=400)).date(),
                                     provider="groq", metric="chat_turns", quantity=3, updated_at=utcnow()))
                await db.commit()
        client.portal.call(add_old_row)

    async def remaining_rows():
        async with session.SessionLocal() as db:
            return len((await db.scalars(select(ProviderUsage))).all())

    with local_client(user_id=None) as client:
        assert client.portal.call(remaining_rows) == 0


# --- Pagination -------------------------------------------------------------------

def test_keyset_pagination_walks_scoped_rows_without_gaps(local_client):
    now = utcnow()

    async def walk():
        async with session.SessionLocal() as db:
            for index in range(5):
                # Two rows share a timestamp to exercise the ID tie-breaker.
                created = now - timedelta(minutes=min(index, 3))
                db.add(SavedMemory(id=f"m{index}", user_id="owner", persona="friend", kind="goal",
                                   content=f"goal {index}", created_at=created, expires_at=now + timedelta(days=1)))
            db.add(SavedMemory(id="other", user_id="someone-else", persona="friend", kind="goal",
                               content="not mine", created_at=now, expires_at=now + timedelta(days=1)))
            await db.commit()
            seen, cursor = [], None
            statement = select(SavedMemory).where(SavedMemory.user_id == "owner")
            while True:
                rows, cursor = await paginate(db, statement, sort_column=SavedMemory.created_at,
                                              id_column=SavedMemory.id, params=PageParams(limit=2, cursor=cursor))
                seen.extend(row.id for row in rows)
                if cursor is None:
                    return seen

    with local_client(user_id=None) as client:
        seen = client.portal.call(walk)
    assert seen == ["m0", "m1", "m2", "m4", "m3"]


def test_cursors_round_trip_and_reject_tampering():
    value = utcnow()
    assert decode_cursor(encode_cursor(value, "id-1")) == (value, "id-1")
    for cursor in ("not-base64!", encode_cursor("x", "y")[:-3] + "zzz", "e30"):
        with pytest.raises(InvalidCursor):
            decode_cursor(cursor)


# --- Logging ----------------------------------------------------------------------

def test_logs_hold_metadata_only(local_client, fake_models, caplog):
    secret = "my secret worry about exams"
    caplog.set_level(logging.DEBUG)
    with local_client("supabase:private-account") as client:
        assert client.post("/chat", json={**PAYLOAD, "message": secret}).status_code == 200
        assert client.request("DELETE", "/memories/abc-123", json={"persona": "friend"}).status_code == 404
    formatter = JsonFormatter()
    output = "\n".join(formatter.format(record) for record in caplog.records)
    assert secret not in output and "supabase:private-account" not in output
    access = [record.event_fields for record in caplog.records if record.getMessage() == "http_request"]
    assert {"method": "DELETE", "path": "/memories/{memory_id}", "status": 404} == {
        key: access[-1][key] for key in ("method", "path", "status")}
    assert account_ref("supabase:private-account") in output


def test_formatter_redacts_credentials_and_drops_exception_messages():
    try:
        raise ValueError("provider said: user@example.com typed something private")
    except ValueError:
        import sys
        record = logging.LogRecord("app", logging.ERROR, __file__, 1,
                                   "key gsk_abcdefghijklmnopqrstuvwx token=abc123 for user@example.com",
                                   None, sys.exc_info())
    line = JsonFormatter().format(record)
    assert "gsk_abcdefghijklmnop" not in line and "abc123" not in line and "user@example.com" not in line
    assert "typed something private" not in line and '"error_type": "ValueError"' in line
