"""Nothing leaves the machine by accident: app.core.egress stops provider requests before they are sent.

Every test here also has conftest's socket guard behind it, so a broken check fails the test instead of
reaching a provider. The child processes use hosts that can't resolve (`.invalid`) and a documentation
address (192.0.2.1), so even a broken check there sends nothing anywhere.
"""
import asyncio
import os
import subprocess
import sys
from pathlib import Path

import httpcore
import httpx
import pytest

from app import llm
from app.config import settings
from app.core import egress
from app.voice import stt, tts

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def wire(monkeypatch):
    """Records anything that gets past the transport, where httpx would open a connection, and stops it."""
    reached = []

    def sync_pool(pool, request):
        reached.append(request.url.host.decode())
        raise httpcore.ConnectError("the test's wire")

    async def async_pool(pool, request):
        reached.append(request.url.host.decode())
        raise httpcore.ConnectError("the test's wire")

    monkeypatch.setattr(httpcore.ConnectionPool, "handle_request", sync_pool)
    monkeypatch.setattr(httpcore.AsyncConnectionPool, "handle_async_request", async_pool)
    return reached


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "not-a-real-key")
    monkeypatch.setattr(settings, "elevenlabs_api_key", "not-a-real-key")
    monkeypatch.setattr(settings, "default_voice_id", "a-voice")
    monkeypatch.setattr(settings, "provider_max_retries", 2)
    for factory in (llm.chat_model, llm.story_model, llm.story_guard_model):
        factory.cache_clear()
    yield
    for factory in (llm.chat_model, llm.story_model, llm.story_guard_model):
        factory.cache_clear()


def test_tests_run_in_offline_mode():
    assert egress.offline() and os.environ[egress.OFFLINE_ENV] == "1"


@pytest.mark.parametrize("value, on", [("1", True), ("true", True), ("YES", True), ("y", True), ("enabled", True),
                                       ("", False), ("0", False), ("false", False), ("No", False), (" off ", False)])
def test_offline_mode_is_off_only_when_switched_off_explicitly(monkeypatch, value, on):
    monkeypatch.setenv(egress.OFFLINE_ENV, value)
    assert egress.offline() is on


def test_a_groq_chat_request_and_every_sdk_retry_are_stopped_before_sending(no_network, wire, keys):
    with pytest.raises(Exception) as caught:
        llm.chat_model().invoke("hello")
    assert isinstance(caught.value.__cause__, egress.Refused) or isinstance(caught.value, egress.Refused)
    assert no_network == ["api.groq.com"] * 3, "the first try and both SDK retries, each refused"
    assert wire == [], "nothing reached the connection pool"
    no_network.clear()


def test_the_async_story_models_are_stopped_and_still_counted(no_network, wire, keys):
    counter = [0]
    token = llm.provider_requests.set(counter)
    try:
        for model in (llm.story_model(), llm.story_guard_model()):
            with pytest.raises(Exception):
                asyncio.run(model.ainvoke("a story"))
    finally:
        llm.provider_requests.reset(token)
    assert no_network == ["api.groq.com"] * 6 and wire == []
    assert counter == [6], "refused requests are counted as sent, so no budget is handed back for them"
    no_network.clear()


def test_elevenlabs_and_transcription_are_stopped_before_sending(no_network, wire, keys):
    with pytest.raises(Exception):
        asyncio.run(tts.synthesize("Good night.", "a-voice"))
    with pytest.raises(Exception):
        asyncio.run(stt.transcribe("note.webm", b"audio"))
    assert set(no_network) == {"api.elevenlabs.io", "api.groq.com"} and wire == []
    no_network.clear()


def test_direct_http_requests_are_stopped_too(no_network, wire):
    async def fetch():
        async with httpx.AsyncClient() as client:
            await client.get("https://example.com/anything")

    with pytest.raises(egress.Refused):
        httpx.get("https://api.groq.com/openai/v1/models")
    with pytest.raises(egress.Refused):
        asyncio.run(fetch())
    assert no_network == ["api.groq.com", "example.com"] and wire == []
    no_network.clear()


def test_loopback_is_allowed_in_offline_mode(wire):
    with pytest.raises(httpx.ConnectError) as caught:
        httpx.get("http://127.0.0.1:9/health")
    assert not isinstance(caught.value, egress.Refused) and wire == ["127.0.0.1"]


def test_outside_offline_mode_an_empty_key_still_stops_provider_requests(no_network, wire, monkeypatch):
    monkeypatch.delenv(egress.OFFLINE_ENV)
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(settings, "elevenlabs_api_key", "")
    with pytest.raises(egress.Refused, match="GROQ_API_KEY is empty"):
        httpx.post("https://api.groq.com/openai/v1/chat/completions", json={})
    with pytest.raises(egress.Refused, match="ELEVENLABS_API_KEY is empty"):
        httpx.post("https://api.elevenlabs.io/v1/text-to-speech/x", json={})
    assert wire == []
    no_network.clear()


def test_a_configured_server_outside_offline_mode_sends_as_before(wire, monkeypatch):
    # Production: keys set, no offline mode. The request reaches the connection pool (the test's wire).
    monkeypatch.delenv(egress.OFFLINE_ENV)
    monkeypatch.setattr(settings, "groq_api_key", "not-a-real-key")
    with pytest.raises(httpx.ConnectError) as caught:
        httpx.post("https://api.groq.com/openai/v1/chat/completions", json={})
    assert not isinstance(caught.value, egress.Refused) and wire == ["api.groq.com"]


def test_with_speech_switched_off_nothing_goes_to_elevenlabs_even_with_a_key(no_network, wire, monkeypatch):
    # The first release ships without spoken replies: TTS_ENABLED stays off on a server that has a key.
    monkeypatch.delenv(egress.OFFLINE_ENV)
    monkeypatch.setattr(settings, "elevenlabs_api_key", "not-a-real-key")
    monkeypatch.setattr(settings, "tts_enabled", False)
    with pytest.raises(egress.Refused, match="TTS_ENABLED is off"):
        httpx.post("https://api.elevenlabs.io/v1/text-to-speech/x", json={})
    with pytest.raises(Exception):
        asyncio.run(tts.synthesize("Good night.", "a-voice"))
    assert set(no_network) == {"api.elevenlabs.io"} and wire == []
    no_network.clear()
    monkeypatch.setattr(settings, "tts_enabled", True)
    with pytest.raises(httpx.ConnectError) as caught:
        httpx.post("https://api.elevenlabs.io/v1/text-to-speech/x", json={})
    assert not isinstance(caught.value, egress.Refused) and wire == ["api.elevenlabs.io"]


def child(code: str, **env) -> str:
    environment = {**os.environ, **env}
    for name, value in env.items():
        if value is None:
            environment.pop(name)
    result = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=environment, capture_output=True,
                            text=True, timeout=60)
    assert result.returncode == 0, result.stderr[-2000:]
    return result.stdout.strip()


CHILD = """
import socket, httpx, app
from app.core import egress
from groq import Groq
seen = []
try: httpx.get("https://offline-check.invalid/x")
except egress.Refused: seen.append("http")
try: socket.create_connection(("192.0.2.1", 9), timeout=1)
except egress.RefusedConnection: seen.append("socket")
try: socket.getaddrinfo("offline-check.invalid", 443)
except egress.RefusedConnection: seen.append("lookup")
try: Groq(api_key="not-a-real-key", base_url="https://offline-check.invalid", max_retries=1).models.list()
except Exception as error: seen.append("sdk" if isinstance(error.__cause__, egress.Refused) else repr(error))
print(",".join(seen))
"""


def test_a_process_started_by_a_test_inherits_offline_mode():
    assert child(CHILD, GROQ_API_KEY="not-a-real-key") == "http,socket,lookup,sdk"


def test_without_offline_mode_sockets_are_left_alone():
    code = "import socket, app; print(hasattr(socket.getaddrinfo, '__wrapped__'), hasattr(socket.socket.connect, '__wrapped__'))"
    assert child(code, SAATHI_OFFLINE=None) == "False False"
    assert child(code) == "True True"


@pytest.mark.parametrize("module", ["relax", "group_chats", "run", "truth_or_dare", "would_you_rather",
                                    "twenty_questions"])
def test_a_live_evaluation_refuses_to_start_in_offline_mode(module, tmp_path, monkeypatch):
    import importlib
    main = importlib.import_module(f"eval.{module}").main
    ledger = tmp_path / "ledger.json"
    ledgered = module in ("relax", "group_chats")
    monkeypatch.setattr(sys, "argv", [module, "--live", *(["--ledger", str(ledger)] if ledgered else [])])
    with pytest.raises(SystemExit) as caught:
        main()
    assert egress.OFFLINE_ENV in str(caught.value.code)
    assert not ledger.exists(), "stopped before a ledger was opened"


def test_the_scratch_server_launcher_forces_offline_mode_and_a_scratch_database(tmp_path):
    sys.path.insert(0, str(BACKEND / "scripts"))
    try:
        import offline_server
    finally:
        sys.path.remove(str(BACKEND / "scripts"))
    env = offline_server.environment(tmp_path, origin="http://localhost:15437")
    assert env[egress.OFFLINE_ENV] == "1"
    assert env["DATABASE_URL"] == f"sqlite+aiosqlite:///{tmp_path.resolve() / 'app.db'}"
    assert env["CHECKPOINT_PATH"] == str(tmp_path.resolve() / "checkpoints.db")
    assert all(env[name] == "" for name in ("GROQ_API_KEY", "ELEVENLABS_API_KEY", "SUPABASE_URL"))
    with pytest.raises(SystemExit, match="outside the repository"):
        offline_server.environment(BACKEND, origin="http://localhost:15437")
