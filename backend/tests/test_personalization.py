import asyncio
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import text

from app.api import chat
from app.config import settings
from app.db import session
from tests.conftest import turn_message

PROFILE = {"preferred_name": "  Nisha  ", "age": 17, "gender": "woman", "preferred_language": "hindi"}


def test_profile_is_persistent_editable_and_account_scoped(local_client, sign_in_test_account):
    with local_client() as client:
        assert client.get("/profile").json() is None
        saved = client.put("/profile", json=PROFILE)
        assert saved.status_code == 200
        assert saved.headers["Cache-Control"] == "no-store"
        assert saved.json() == {**PROFILE, "preferred_name": "Nisha", "hindi_address": "neutral"}
        sign_in_test_account(client, "other-user")
        assert client.get("/profile").json() is None
        assert client.put("/profile", json={**PROFILE, "preferred_name": "Other"}).status_code == 200

    with local_client() as client:
        assert client.get("/profile").json() == saved.json()
        updated = client.put("/profile", json={**PROFILE, "age": 18, "gender": None, "preferred_language": "hinglish", "hindi_address": "feminine"})
        assert updated.status_code == 200
        assert client.get("/profile").json() == updated.json()


def test_profile_requires_auth_allowed_origin_and_valid_preferences(local_client, sign_in_test_account):
    with local_client(user_id=None) as client:
        assert client.get("/profile").status_code == 401
        assert client.put("/profile", json=PROFILE).status_code == 401
        sign_in_test_account(client, "integration-user")
        assert client.put("/profile", json=PROFILE, headers={"Origin": "https://elsewhere.example"}).status_code == 403
        for invalid in ({"age": True}, {"age": 0}, {"preferred_name": "   "}, {"preferred_language": "unknown"}):
            assert client.put("/profile", json={**PROFILE, **invalid}).status_code == 422
        assert client.get("/profile").json() is None


def test_profile_saves_only_over_the_version_the_client_read(local_client):
    with local_client() as client:
        first = client.put("/profile", json=PROFILE).json()
        newer = client.put("/profile", json={**PROFILE, "preferred_name": "Nisha N", "expected": first})
        assert newer.status_code == 200 and newer.json()["preferred_name"] == "Nisha N"
        assert "expected" not in newer.json()

        # A form opened before that change tries to save over it.
        stale = client.put("/profile", json={**PROFILE, "age": 18, "expected": first})
        assert stale.status_code == 409
        body = stale.json()
        assert body["code"] == "profile_changed"
        assert body["current"] == client.get("/profile").json() == newer.json()
        assert "Nisha N" not in body["detail"], "the message names no profile values"

        # Clients that don't send what they read keep the old behaviour.
        assert client.put("/profile", json={**PROFILE, "age": 19}).status_code == 200
        assert client.get("/profile").json()["age"] == 19


def test_an_expected_profile_matches_legacy_rows_and_needs_a_stored_profile(local_client):
    with local_client() as client:
        expected = {"preferred_name": "Old", "age": None, "gender": None, "preferred_language": "english", "hindi_address": "neutral"}
        missing = client.put("/profile", json={**PROFILE, "expected": expected})
        assert missing.status_code == 409 and missing.json()["current"] is None
        assert client.get("/profile").json() is None

        async def legacy():
            async with session.SessionLocal() as db:
                await db.execute(text("INSERT INTO users (id, name, is_adult, created_at) VALUES ('integration-user', 'Old', 0, CURRENT_TIMESTAMP)"))
                await db.commit()

        client.portal.call(legacy)
        assert client.get("/profile").json() == expected, "unset language and address read as their defaults"
        saved = client.put("/profile", json={**PROFILE, "expected": expected})
        assert saved.status_code == 200
        assert client.get("/profile").json() == saved.json()


def test_two_saves_from_the_same_version_at_once_keep_exactly_one(local_client):
    from types import SimpleNamespace

    from app.api import profile as profile_api
    from app.core.errors import AppError

    with local_client() as client:
        first = client.put("/profile", json=PROFILE).json()
        account = SimpleNamespace(id="integration-user")

        async def race():
            async def save(name):
                body = profile_api.ProfileUpdate(**{**PROFILE, "preferred_name": name, "expected": first})
                try:
                    return (await profile_api.save_profile(body, account)).preferred_name
                except AppError as error:
                    return error.code

            return await asyncio.gather(*(save(f"Name {number}") for number in range(6)))

        for _ in range(3):
            client.put("/profile", json=PROFILE)
            results = client.portal.call(race)
            winners = [result for result in results if result != "profile_changed"]
            assert len(winners) == 1, results
            assert client.get("/profile").json()["preferred_name"] == winners[0]


@pytest.mark.parametrize("character", ["partner", "aditya", "kiara"])
def test_partner_gate_checks_persisted_age_before_text_or_transcription(local_client, fake_models, monkeypatch, character):
    transcribe = AsyncMock(return_value="Hello")
    monkeypatch.setattr(chat, "transcribe", transcribe)
    payload = {"persona": character, "message": "Hello", "is_adult": True}
    with local_client() as client:
        assert client.post("/chat", json=payload).status_code == 403
        assert client.put("/profile", json=PROFILE).status_code == 200
        assert client.post("/chat", json=payload).status_code == 403
        blocked_voice = client.post("/chat/voice", data={"persona": character, "is_adult": "true"},
                                    files={"audio": ("note.webm", b"voice", "audio/webm")})
        assert blocked_voice.status_code == 403
        fake_models["chat"].invoke.assert_not_called()
        transcribe.assert_not_awaited()
        assert client.put("/profile", json={**PROFILE, "age": 18, "preferred_language": "english"}).status_code == 200
        assert client.post("/chat", json={**payload, "is_adult": False}).status_code == 200
        assert client.post("/chat/voice", data={"persona": character},
                           files={"audio": ("note.webm", b"voice", "audio/webm")}).status_code == 200
        transcribe.assert_awaited_once()


def test_turn_uses_private_profile_context_and_keeps_profile_out_of_checkpoint(local_client, fake_models):
    original = "आज का दिन थोड़ा भारी लग रहा है।"
    fake_models["chat"].invoke.return_value = turn_message(original, language="hindi")
    with local_client() as client:
        assert client.put("/profile", json=PROFILE).status_code == 200
        response = client.post("/chat", json={"persona": "meera", "message": "Long day.", "user_name": "Spoofed", "persona_name": "Imposter"})
        assert response.json()["reply"] == original
        fake_models["chat"].invoke.assert_called_once()
        prompt = fake_models["chat"].invoke.call_args.args[0][0].content
        assert '"Nisha"' in prompt and "Use it sparingly" in prompt
        assert "The user is a teenager" in prompt and "natural Hindi in Devanagari" in prompt
        assert "user's address form is neutral" in prompt
        assert "Spoofed" not in prompt and "Imposter" not in prompt and "test@example" not in prompt

        async def persisted():
            return (await client.app.state.graph.aget_state({"configurable": {"thread_id": "integration-user:meera"}})).values

        values = client.portal.call(persisted)
        assert not {"preferred_name", "preferred_language", "age_group", "hindi_address", "user_name"} & values.keys()
        assert "Nisha" not in str(values)


def test_character_history_keeps_legacy_thread_and_separates_siblings(local_client, fake_models):
    first = "I am bringing a guitar to the picnic."
    payload = {"message": first, "conversation_id": "existing-chat"}
    with local_client() as client:
        assert client.post("/chat", json={**payload, "persona": "friend"}).status_code == 200
        for character, sees_earlier in (("meera", False), ("aarav", True)):
            assert client.post("/chat", json={**payload, "persona": character, "message": "Can we talk about today?"}).status_code == 200
            prompt = fake_models["chat"].invoke.call_args.args[0]
            assert any(message.content == first for message in prompt) is sees_earlier


def test_each_character_can_route_an_explicit_voice_to_its_configured_id(local_client, fake_models, monkeypatch,
                                                                          speech_on):
    monkeypatch.setattr(settings, "character_voice_ids", {"meera": "voice-meera", "kabir": "voice-kabir"})
    synthesize = AsyncMock(return_value=b"audio")
    monkeypatch.setattr(chat, "synthesize", synthesize)
    fake_models["chat"].invoke.return_value = turn_message("Of course. What would you like to talk about?", intent="casual")
    with local_client() as client:
        for character in ("meera", "kabir"):
            response = client.post("/chat", json={"persona": character, "message": "Send me a voice note"})
            assert response.json()["audio_b64"] == "YXVkaW8="
            assert synthesize.await_args.args[1] == f"voice-{character}"


def test_legacy_profile_and_memory_columns_are_added_without_losing_rows(local_client):
    async def seed_old_schema():
        async with session.engine.begin() as connection:
            await connection.execute(text("CREATE TABLE users (id VARCHAR PRIMARY KEY, name VARCHAR NOT NULL, is_adult BOOLEAN NOT NULL, created_at DATETIME NOT NULL)"))
            await connection.execute(text("INSERT INTO users VALUES ('integration-user', 'Legacy name', TRUE, '2025-01-01 00:00:00')"))
            await connection.execute(text("CREATE TABLE saved_memories (id VARCHAR PRIMARY KEY, user_id VARCHAR NOT NULL, persona VARCHAR NOT NULL, kind VARCHAR NOT NULL, content VARCHAR(200) NOT NULL, created_at DATETIME NOT NULL, expires_at DATETIME NOT NULL)"))
            await connection.execute(text("INSERT INTO saved_memories VALUES ('old-detail', 'integration-user', 'friend', 'preference', 'I like maps', '2025-01-01 00:00:00', '2099-01-01 00:00:00')"))

    asyncio.run(seed_old_schema())
    for _ in range(2):
        with local_client() as client:
            profile = client.get("/profile").json()
            assert profile["preferred_name"] == "Legacy name" and profile["age"] is None
            assert client.post("/chat", json={"persona": "kiara", "message": "Hi"}).status_code == 403
            saved = client.get("/memories", params={"persona": "aarav"}).json()
            assert len(saved) == 1 and saved[0]["id"] == "old-detail" and saved[0]["shared"] is False
