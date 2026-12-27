import os
import socket
import sys
from contextlib import contextmanager
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from unittest.mock import Mock

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Environment variables beat backend/.env, so a developer's real keys, databases and chess engine stay
# out of the tests. The database path can't be opened: a test that forgets `local_client` fails.
# SAATHI_OFFLINE turns on app.core.egress's offline mode before the app is imported, in this process and in
# every process a test starts.
NO_DATABASE = str(Path(__file__).with_name("use-the-local_client-fixture") / "none.db")
os.environ.update(GROQ_API_KEY="", ELEVENLABS_API_KEY="", SUPABASE_URL="", SUPABASE_PUBLISHABLE_KEY="",
                  METRICS_TOKEN="", DATABASE_URL=f"sqlite+aiosqlite:///{NO_DATABASE}", CHECKPOINT_PATH=NO_DATABASE,
                  CHESS_ENGINE_PATH="not-installed", SAATHI_OFFLINE="1")
# Speech and the Voice Lounge are off as shipped, whatever backend/.env says. Their tests turn them on with
# `speech_on` and `lounge_on`; setting the variables runs the whole suite with them on.
os.environ.setdefault("TTS_ENABLED", "false")
os.environ.setdefault("VOICE_LOUNGE_ENABLED", "false")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Fail any test that tries to leave this machine, even if the app handles the error."""
    attempts = []

    def guard(real):
        def call(*args, **kwargs):
            # getaddrinfo(host, port) or socket.connect((host, port)); a Unix socket's address is a string.
            target = args[1] if args and isinstance(args[0], socket.socket) else args
            host = target[0] if isinstance(target, tuple) else None
            if host not in (None, "", "localhost", "127.0.0.1", "::1"):
                attempts.append(host)
                raise OSError("tests can't use the network")
            return real(*args, **kwargs)
        return call

    for owner, name in ((socket, "getaddrinfo"), (socket.socket, "connect"), (socket.socket, "connect_ex")):
        monkeypatch.setattr(owner, name, guard(getattr(owner, name)))
    # httpx requests are stopped earlier, in its transports, before they reach a socket.
    from app.core import egress
    monkeypatch.setattr(egress, "observer", attempts.append)
    yield attempts
    assert not attempts, f"this test tried to reach {attempts[0]}"


def turn_message(reply="That sounds really hard. What has been weighing on you most?", **updates):
    from langchain_core.messages import AIMessage
    from app.graph.nodes.understand import CompanionTurn
    values = dict(reply=reply, crisis=False, emotion="anxiety", intensity=.7,
                  confidence=.8, intent="comfort", language="english", topic="exams", strategy="reflection")
    values.update(updates)
    return AIMessage(CompanionTurn(**values).model_dump_json())


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    # Rate-limit windows are process-wide; start every test with empty windows.
    from app.core.limits import limiter
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture(autouse=True)
def fresh_turn_state():
    # Metrics and the active-turn guard are process-wide too.
    from app import llm
    from app.services import provider_gate, turns
    from app.services.metrics import metrics
    metrics.reset()
    provider_gate.reset()
    llm.reset_spend_alert()
    turns._active_threads.clear()
    yield
    turns._active_threads.clear()


@pytest.fixture(autouse=True)
def fenced_writes(monkeypatch):
    """The account fence (app.db.fence) as the tests need it. Setup code that writes rows directly, outside
    any request, acts as an operator would. Every HTTP request still starts strict, because the request
    middleware sets that, and is fenced by `current_account`, so the app's own paths are checked exactly
    as in production. A transaction left open during a provider call, or a nested fenced transaction,
    fails the test instead of being logged. tests/test_fence.py checks the production default."""
    from app.db import fence
    monkeypatch.setattr(fence, "DEFAULT", fence.LIFTED)
    monkeypatch.setattr(fence, "POLICY", "raise")


@pytest.fixture(autouse=True)
def fresh_ledger_guard():
    """The deletion ledger's guard and the readiness cache are process-wide: each test starts with neither."""
    from app.api import health
    from app.services.ledger_guard import guard
    guard.reset()
    health.reset()
    yield
    guard.reset()
    health.reset()


@pytest.fixture(autouse=True)
def no_deletion_worker(monkeypatch):
    """The account deletion worker runs on its own timer in a real backend. Tests call its `tick` instead,
    so nothing runs between their steps; tests/test_account_deletion.py starts it once through the lifespan."""
    from app.config import settings
    from app.services import account_deletion
    monkeypatch.setattr(settings, "account_deletion_worker_enabled", False)
    monkeypatch.setattr(account_deletion, "_unclosed", {})


@pytest.fixture
def speech_on(monkeypatch):
    """Spoken replies and Relax narration, which TTS_ENABLED keeps off by default."""
    from app.config import settings
    monkeypatch.setattr(settings, "tts_enabled", True)


@pytest.fixture
def lounge_on(monkeypatch, speech_on):
    """The deferred Voice Lounge's voice choices, with speech."""
    from app.config import settings
    monkeypatch.setattr(settings, "voice_lounge_enabled", True)


@pytest.fixture
def fake_models(monkeypatch):
    from langchain_core.messages import AIMessage
    from app.graph.nodes import respond, safety
    model = Mock()
    model.bind.return_value = model
    model.invoke.return_value = turn_message()
    monkeypatch.setattr(respond, "chat_model", lambda: model)
    guard = Mock()
    guard.invoke.return_value = AIMessage("OK")
    monkeypatch.setattr(safety, "guard_model", lambda: guard)
    monkeypatch.setattr("app.graph.nodes.voice_decision.random.random", lambda: 1.0)
    return {"chat": model, "guard": guard}


@pytest.fixture
def sign_in_test_account():
    from app.api.auth import cookie_name
    from app.db import session
    from app.db.models import AuthSession, utcnow

    def sign_in(client, user_id):
        token = token_urlsafe(32)

        async def save():
            from app.db import fence
            with fence.lifted():            # setup, as an operator: also under the production default
                async with session.SessionLocal() as db:
                    db.add(AuthSession(token_hash=sha256(token.encode()).hexdigest(),
                                       user_id=user_id, email=f"{user_id}@example.com",
                                       expires_at=utcnow() + timedelta(days=1)))
                    await db.commit()

        client.portal.call(save)
        client.cookies.set(cookie_name(), token)

    return sign_in


@pytest.fixture
def local_client(tmp_path, monkeypatch, sign_in_test_account):
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app import main
    from app.api import chat
    from app.db import session

    database_url = f"sqlite+aiosqlite:///{tmp_path / 'app.db'}"
    engine = create_async_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(main.settings, "database_url", database_url)
    monkeypatch.setattr(main.settings, "checkpoint_path", str(tmp_path / "checkpoints.db"))
    monkeypatch.setattr(main.settings, "auth_cookie_secure", True)
    monkeypatch.setattr(main.settings, "auth_session_days", 30)
    monkeypatch.setattr(main.settings, "cors_origins", ["http://localhost:5173"])
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(session, "engine", engine)
    monkeypatch.setattr(session, "SessionLocal", sessions)
    monkeypatch.setattr(chat, "SessionLocal", sessions)
    monkeypatch.setattr(chat, "_last_notice", {})

    # Each context runs the real lifespan with fresh graph/checkpointer resources.
    @contextmanager
    def client(user_id="integration-user"):
        with TestClient(main.app, base_url="https://testserver",
                        headers={"Origin": "http://localhost:5173"}) as browser:
            if user_id:
                sign_in_test_account(browser, user_id)
            yield browser

    return client
