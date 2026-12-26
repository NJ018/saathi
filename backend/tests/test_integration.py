import asyncio
import base64
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import inspect, text

from tests.conftest import turn_message

from app.api import chat
from app import main
from app.graph import fenced_saver
from app.db.models import Base, UsageEvent
from app.db import session


PAYLOAD = {"persona": "friend", "message": "Exams worry me"}


def test_postgres_startup_selects_postgres_checkpointer(local_client, monkeypatch):
    saver = InMemorySaver()
    saver.setup = AsyncMock()
    connections = []

    @asynccontextmanager
    async def open_saver(connection_string):
        connections.append(connection_string)
        yield saver

    adopt = AsyncMock(return_value={})
    monkeypatch.setattr(main.settings, "database_url", "postgresql+psycopg://test:test@localhost/test")
    monkeypatch.setattr(fenced_saver.FencedPostgresSaver, "from_conn_string", open_saver)
    # Adoption reads PostgreSQL's checkpoint tables, which this stand-in saver doesn't have.
    monkeypatch.setattr(main.conversations, "adopt", adopt)
    with local_client() as client:
        assert client.get("/health").status_code == 200
    assert connections == ["postgresql://test:test@localhost/test"]
    saver.setup.assert_awaited_once()
    adopt.assert_awaited_once_with(saver)


def test_startup_chat_logging_and_memory_after_restart(local_client, fake_models):
    with local_client() as client:
        assert client.get("/health").json() == {"ok": True}
        first = client.post("/chat", json=PAYLOAD)
        assert first.status_code == 200
        assert first.json()["ai_notice"]
        assert set(first.json()) == {"reply", "crisis", "audio_b64", "transcript", "ai_notice", "replayed", "forget_request",
                                     "context_generation"}
        assert first.json()["replayed"] is False
        assert first.json()["context_generation"] == 1

    # Re-enter lifespan: reopen the on-disk checkpoint with a newly compiled graph.
    with local_client() as client:
        second = client.post("/chat", json={**PAYLOAD, "message": "Do you remember?"})
        assert second.status_code == 200
        messages = fake_models["chat"].invoke.call_args.args[0]
        assert any(message.content == PAYLOAD["message"] for message in messages)
        assert second.json()["ai_notice"] is None

        async def event_count():
            async with session.engine.connect() as connection:
                return (await connection.execute(text("SELECT COUNT(*) FROM usage_events"))).scalar_one()

        assert client.portal.call(event_count) == 2


def test_new_turn_resets_retries_and_does_not_leak_history(local_client, fake_models, sign_in_test_account):
    fake_models["chat"].invoke.side_effect = [
        turn_message("You only need me."), turn_message("That was a difficult day. Take your time."),
        turn_message("A fresh turn can go at your pace."), turn_message("Hey, good to see you."),
    ]
    with local_client() as client:
        assert client.post("/chat", json=PAYLOAD).status_code == 200
        assert client.post("/chat", json={**PAYLOAD, "message": "Next turn"}).status_code == 200

        async def state():
            snapshot = await client.app.state.graph.aget_state(
                {"configurable": {"thread_id": "integration-user:friend"}}
            )
            return snapshot.values

        assert client.portal.call(state)["retries"] == 0
        sign_in_test_account(client, "another-user")
        assert client.post("/chat", json={**PAYLOAD, "user_id": "integration-user", "message": "Hello"}).status_code == 200
        messages = fake_models["chat"].invoke.call_args.args[0]
        assert all(message.content != PAYLOAD["message"] for message in messages)


def test_voice_transcript_and_playable_audio_payload(local_client, fake_models, monkeypatch, speech_on):
    transcribe = AsyncMock(return_value="मुझे परीक्षाओं की चिंता है")
    synthesize = AsyncMock(return_value=b"fake-mp3-bytes")
    monkeypatch.setattr(chat, "transcribe", transcribe)
    monkeypatch.setattr(chat, "synthesize", synthesize)
    monkeypatch.setattr("app.graph.nodes.voice_decision.random.random", lambda: 0.0)
    with local_client() as client:
        response = client.post(
            "/chat/voice", data={"persona": "friend", "is_adult": "false"},
            files={"audio": ("note.webm", b"recorded-audio", "audio/webm")},
        )
    assert response.status_code == 200
    assert response.json()["transcript"] == "मुझे परीक्षाओं की चिंता है"
    assert base64.b64decode(response.json()["audio_b64"]) == b"fake-mp3-bytes"
    transcribe.assert_awaited_once_with("note.webm", b"recorded-audio")
    synthesize.assert_awaited_once()


def test_empty_voice_transcript_is_rejected(local_client, fake_models, monkeypatch):
    monkeypatch.setattr(chat, "transcribe", AsyncMock(return_value=""))
    with local_client() as client:
        response = client.post(
            "/chat/voice", data={"persona": "friend"},
            files={"audio": ("note.webm", b"silence", "audio/webm")},
        )
    assert response.status_code == 400
    fake_models["chat"].invoke.assert_not_called()


def test_disabling_occasional_voice_keeps_explicit_requests(local_client, fake_models, monkeypatch, speech_on):
    synthesize = AsyncMock(return_value=b"voice-audio")
    monkeypatch.setattr(chat, "synthesize", synthesize)
    monkeypatch.setattr("app.graph.nodes.voice_decision.random.random", lambda: 0.0)
    with local_client() as client:
        normal = client.post("/chat", json={**PAYLOAD, "voice_replies": False})
        assert normal.status_code == 200
        assert normal.json()["audio_b64"] is None
        synthesize.assert_not_awaited()
        fake_models["chat"].invoke.return_value = turn_message("Hey, a little company for your day.", intent="casual", strategy="other")
        requested = client.post("/chat", json={**PAYLOAD, "voice_replies": False, "message": "Send me a voice note"})
        assert requested.status_code == 200
        assert base64.b64decode(requested.json()["audio_b64"]) == b"voice-audio"


def test_memory_opt_out_and_new_conversations_do_not_reuse_context(local_client, fake_models):
    with local_client() as client:
        assert client.post("/chat", json={**PAYLOAD, "remember": False}).status_code == 200
        assert client.post("/chat", json={**PAYLOAD, "remember": False, "message": "Second message"}).status_code == 200
        messages = fake_models["chat"].invoke.call_args.args[0]
        assert all(message.content != PAYLOAD["message"] for message in messages)
        assert client.post("/chat", json={**PAYLOAD, "conversation_id": "one"}).status_code == 200
        assert client.post("/chat", json={**PAYLOAD, "conversation_id": "two", "message": "Fresh conversation"}).status_code == 200
        messages = fake_models["chat"].invoke.call_args.args[0]
        assert all(message.content != PAYLOAD["message"] for message in messages)


def test_requested_voice_is_returned_without_random_selection_and_resets_next_turn(
    local_client, fake_models, monkeypatch, speech_on
):
    synthesize = AsyncMock(return_value=b"requested-voice-audio")
    monkeypatch.setattr(chat, "synthesize", synthesize)
    fake_models["chat"].invoke.return_value = turn_message("I'm here.")
    with local_client() as client:
        requested = client.post("/chat", json={**PAYLOAD, "message": "I want voice note"})
        assert requested.status_code == 200
        assert base64.b64decode(requested.json()["audio_b64"]) == b"requested-voice-audio"
        system_prompt = fake_models["chat"].invoke.call_args.args[0][0].content
        assert "The user requested a voice note for this turn" in system_prompt

        normal = client.post("/chat", json={**PAYLOAD, "message": "How are you?"})
        assert normal.status_code == 200
        assert normal.json()["audio_b64"] is None
    synthesize.assert_awaited_once()


def test_legacy_usage_table_is_renamed_without_losing_rows(local_client):
    async def upgrade():
        async with session.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            await connection.execute(UsageEvent.__table__.insert().values(
                id=42, user_id="legacy-user", persona="friend", message_chars=5
            ))
            await connection.execute(text("ALTER TABLE usage_events RENAME TO usuage_events"))
        await session.init_db()
        async with session.engine.connect() as connection:
            tables = await connection.run_sync(lambda conn: inspect(conn).get_table_names())
            assert "usage_events" in tables
            assert "usuage_events" not in tables
            assert (await connection.execute(text("SELECT id FROM usage_events"))).scalar_one() == 42
        await session.engine.dispose()

    asyncio.run(upgrade())


def test_voice_lounge_reuses_configured_voices_and_supports_text_replies(local_client, fake_models, monkeypatch, lounge_on):
    monkeypatch.setattr(chat.settings, "elevenlabs_api_key", "test-key")
    monkeypatch.setattr(chat.settings, "default_voice_id", "stock-default")
    monkeypatch.setattr(chat.settings, "character_voice_ids", {"aarav": "stock-aarav"})
    transcribe = AsyncMock(return_value="Hello from the lounge")
    synthesize = AsyncMock(return_value=b"voice-audio")
    monkeypatch.setattr(chat, "transcribe", transcribe)
    monkeypatch.setattr(chat, "synthesize", synthesize)
    data = {"persona": "aarav", "voice_replies": "false", "conversation_id": "saved-thread"}
    audio = {"audio": ("note.mp4", b"recorded", "audio/mp4")}

    with local_client() as client:
        characters = {character["key"]: character for category in client.get("/personas").json() for character in category["characters"]}
        assert characters["aarav"]["lounge_voices"] == ["companion", "default"]
        assert characters["meera"]["lounge_voices"] == ["companion"]
        assert characters["kabir"]["lounge_voices"] == []
        assert "stock-aarav" not in str(characters)

        for mode, voice_id in [("companion", "stock-aarav"), ("default", "")]:
            response = client.post("/chat/voice", data={**data, "voice_mode": mode}, files=audio)
            assert response.status_code == 200
            assert response.json()["transcript"] == "Hello from the lounge"
            assert base64.b64decode(response.json()["audio_b64"]) == b"voice-audio"
            assert synthesize.await_args.args[1] == voice_id

        transcribe.return_value = "Send me a voice note"
        for persona, mode in [("aarav", "text"), ("kabir", "companion"), ("meera", "default")]:
            response = client.post("/chat/voice", data={**data, "persona": persona, "voice_mode": mode}, files=audio)
            assert response.status_code == 200
            assert response.json()["audio_b64"] is None

        transcribe.return_value = "I want to die"
        crisis = client.post("/chat/voice", data={**data, "voice_mode": "companion"}, files=audio)
        assert crisis.status_code == 200
        assert crisis.json()["crisis"] is True
        assert crisis.json()["audio_b64"] is None

    assert synthesize.await_count == 2
    assert all(call.args[0] == "note.mp4" for call in transcribe.await_args_list)
