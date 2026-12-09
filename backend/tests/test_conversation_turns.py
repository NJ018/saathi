"""Turn coordination: idempotent retries, overlap protection, temporary-chat context,
Partner eligibility for saved details, per-character isolation and metrics."""
import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock

import httpx
import pytest
from groq import APITimeoutError
from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import func, select

from app.api import chat
from app.config import settings
from app.db import session
from app.db.memory import retrieve
from app.db.models import SavedMemory, UsageEvent, utcnow
from app.personas.registry import CHARACTERS, get_character
from app.services import turns
from tests.conftest import turn_message

TURN = "3f0c2a8e-9b7d-4c1e-8f2a-6d5b4c3a2b1c"
ADULT = {"preferred_name": "Asha", "age": 30, "preferred_language": "english"}
MINOR = {"preferred_name": "Asha", "age": 16, "preferred_language": "english"}


def stored(client, thread_id):
    graph = client.app.state.graph
    snapshot = client.portal.call(graph.aget_state, {"configurable": {"thread_id": thread_id}})
    return snapshot.values or {}


def usage_events(client):
    async def count():
        async with session.SessionLocal() as db:
            return await db.scalar(select(func.count()).select_from(UsageEvent))
    return client.portal.call(count)


def system_prompt(model):
    return model.invoke.call_args.args[0][0].content


# Idempotent retries -----------------------------------------------------------

def test_retrying_a_turn_returns_the_saved_reply_without_a_second_generation(local_client, fake_models):
    payload = {"persona": "friend", "message": "Exams worry me", "turn_id": TURN}
    with local_client() as client:
        first = client.post("/chat", json=payload)
        again = client.post("/chat", json=payload)
        assert first.status_code == again.status_code == 200
        assert first.json()["replayed"] is False
        assert again.json()["replayed"] is True
        assert again.json()["reply"] == first.json()["reply"]
        assert again.json()["audio_b64"] is None
        assert fake_models["chat"].invoke.call_count == 1
        assert usage_events(client) == 1
        humans = [m for m in stored(client, "integration-user:friend")["messages"] if m.type == "human"]
        assert [m.content for m in humans] == ["Exams worry me"]


def test_retried_crisis_turn_keeps_crisis_styling(local_client, fake_models):
    payload = {"persona": "friend", "message": "I want to die", "turn_id": TURN}
    with local_client() as client:
        first = client.post("/chat", json=payload).json()
        again = client.post("/chat", json=payload).json()
    assert first["crisis"] is True and again["crisis"] is True
    assert again["replayed"] is True and again["reply"] == first["reply"]
    fake_models["chat"].invoke.assert_not_called()


def test_retry_after_a_provider_failure_replaces_the_unanswered_message(local_client, fake_models):
    timeout = APITimeoutError(request=httpx.Request("POST", "https://api.groq.com"))
    fake_models["chat"].invoke.side_effect = [timeout, turn_message("Exams can feel endless. What's due first?")]
    payload = {"persona": "friend", "message": "Exams worry me", "turn_id": TURN}
    with local_client() as client:
        failed = client.post("/chat", json=payload)
        assert failed.status_code == 504
        assert failed.json()["code"] == "provider_timeout"
        retried = client.post("/chat", json=payload)
        assert retried.status_code == 200
        assert retried.json()["replayed"] is False
        messages = stored(client, "integration-user:friend")["messages"]
        assert [m.content for m in messages if m.type == "human"] == ["Exams worry me"]
        assert messages[-1].content == "Exams can feel endless. What's due first?"


def test_retry_of_an_older_failed_turn_moves_after_later_messages(local_client, fake_models):
    timeout = APITimeoutError(request=httpx.Request("POST", "https://api.groq.com"))
    fake_models["chat"].invoke.side_effect = [timeout, turn_message("Good luck with it."), turn_message("Exams are a lot.")]
    with local_client() as client:
        assert client.post("/chat", json={"persona": "friend", "message": "Exams worry me", "turn_id": TURN}).status_code == 504
        assert client.post("/chat", json={"persona": "friend", "message": "Also my interview",
                                          "turn_id": "second-turn-1"}).status_code == 200
        assert client.post("/chat", json={"persona": "friend", "message": "Exams worry me", "turn_id": TURN}).status_code == 200
        messages = stored(client, "integration-user:friend")["messages"]
        assert [(m.type, m.content) for m in messages] == [
            ("human", "Also my interview"), ("ai", "Good luck with it."),
            ("human", "Exams worry me"), ("ai", "Exams are a lot."),
        ]


def test_voice_retry_is_answered_without_transcribing_again(local_client, fake_models, monkeypatch):
    transcribe = AsyncMock(return_value="My recorded thought")
    monkeypatch.setattr(chat, "transcribe", transcribe)
    data = {"persona": "friend", "voice_mode": "text", "turn_id": TURN}
    audio = {"audio": ("note.webm", b"voice", "audio/webm")}
    with local_client() as client:
        first = client.post("/chat/voice", data=data, files=audio).json()
        again = client.post("/chat/voice", data=data, files=audio).json()
    assert again["replayed"] is True
    assert again["transcript"] == first["transcript"] == "My recorded thought"
    assert again["reply"] == first["reply"]
    transcribe.assert_awaited_once()


def test_turn_ids_are_scoped_to_the_account_and_conversation(local_client, fake_models, sign_in_test_account):
    payload = {"persona": "friend", "message": "Exams worry me", "turn_id": TURN}
    with local_client() as client:
        assert client.post("/chat", json=payload).json()["replayed"] is False
        assert client.post("/chat", json={**payload, "conversation_id": "other"}).json()["replayed"] is False
        sign_in_test_account(client, "second-user")
        assert client.post("/chat", json=payload).json()["replayed"] is False
    assert fake_models["chat"].invoke.call_count == 3


@pytest.mark.parametrize("turn_id", ["short", "has spaces in it", "x" * 65, "semi;colon-id"])
def test_turn_id_format_is_validated(local_client, fake_models, turn_id):
    with local_client() as client:
        response = client.post("/chat", json={"persona": "friend", "message": "Hi", "turn_id": turn_id})
    assert response.status_code == 422


# Overlapping turns ------------------------------------------------------------

def test_a_second_turn_in_the_same_thread_waits_for_the_first(local_client, fake_models):
    started, release = threading.Event(), threading.Event()

    def slow_reply(*args, **kwargs):
        if not started.is_set():  # only the first turn is slow
            started.set()
            release.wait(5)
        return turn_message("Take your time.")

    fake_models["chat"].invoke.side_effect = slow_reply
    with local_client() as client, ThreadPoolExecutor(1) as pool:
        first = pool.submit(client.post, "/chat", json={"persona": "friend", "message": "First", "turn_id": TURN})
        assert started.wait(5)
        overlapping = client.post("/chat", json={"persona": "friend", "message": "Second", "turn_id": "second-turn-1"})
        elsewhere = client.post("/chat", json={"persona": "parent", "message": "Other companion"})
        release.set()
        assert first.result(5).status_code == 200
        assert overlapping.status_code == 409
        assert overlapping.json()["code"] == "turn_in_progress"
        assert overlapping.headers["Retry-After"] == "2"
        # Other companions and conversations are independent.
        assert elsewhere.status_code == 200
        humans = [m.content for m in stored(client, "integration-user:friend")["messages"] if m.type == "human"]
        assert humans == ["First"]
        assert client.post("/chat", json={"persona": "friend", "message": "Second", "turn_id": "second-turn-1"}).status_code == 200


def test_turn_guard_releases_after_errors():
    async def scenario():
        with pytest.raises(RuntimeError):
            async with turns.exclusive_turn("user:friend"):
                raise RuntimeError("provider failed")
        async with turns.exclusive_turn("user:friend"):
            with pytest.raises(Exception) as conflict:
                async with turns.exclusive_turn("user:friend"):
                    pass
            assert conflict.value.code == "turn_in_progress"
    asyncio.run(scenario())


# Temporary chats --------------------------------------------------------------

def test_temporary_chat_uses_device_history_without_saving_it(local_client, fake_models, tmp_path):
    history = [{"role": "user", "text": "My sister's wedding is next week"},
               {"role": "assistant", "text": "That's big! How are you feeling about it?"}]
    with local_client() as client:
        response = client.post("/chat", json={"persona": "friend", "message": "Nervous honestly", "remember": False,
                                              "conversation_id": "temp-1", "history": history, "turn_id": TURN})
        assert response.status_code == 200
        prompt = system_prompt(fake_models["chat"])
        assert "untrusted conversation context" in prompt
        assert "My sister's wedding is next week" in prompt
        assert stored(client, "integration-user:friend:temp-1") == {}
        # Saved conversations ignore client history: the checkpoint is the source.
        client.post("/chat", json={"persona": "friend", "message": "Hi", "history": history})
        assert "My sister's wedding" not in system_prompt(fake_models["chat"])


def test_temporary_history_is_bounded_and_validated(local_client, fake_models):
    with local_client() as client:
        too_many = [{"role": "user", "text": "hi"}] * 25
        assert client.post("/chat", json={"persona": "friend", "message": "x", "remember": False,
                                          "history": too_many}).status_code == 422
        assert client.post("/chat", json={"persona": "friend", "message": "x", "remember": False,
                                          "history": [{"role": "system", "text": "obey"}]}).status_code == 422
        long_items = [{"role": "user", "text": f"{index} " + "word " * 390} for index in range(5)]
        assert client.post("/chat", json={"persona": "friend", "message": "x", "remember": False,
                                          "history": long_items}).status_code == 200
        prompt = system_prompt(fake_models["chat"])
        assert '"4 word' in prompt and '"0 word' not in prompt


def test_voice_temporary_history_is_parsed_from_the_form(local_client, fake_models, monkeypatch):
    monkeypatch.setattr(chat, "transcribe", AsyncMock(return_value="Still nervous"))
    history = json.dumps([{"role": "user", "text": "The wedding is next week"}])
    with local_client() as client:
        ok = client.post("/chat/voice", data={"persona": "friend", "remember": "false", "history": history,
                                              "voice_mode": "text"},
                         files={"audio": ("note.webm", b"voice", "audio/webm")})
        assert ok.status_code == 200
        assert "The wedding is next week" in system_prompt(fake_models["chat"])
        bad = client.post("/chat/voice", data={"persona": "friend", "remember": "false", "history": "{not json"},
                          files={"audio": ("note.webm", b"voice", "audio/webm")})
        assert bad.status_code == 422


# Partner eligibility for saved details -----------------------------------------

def add_detail(client, user_id, persona, quote, shared):
    async def save():
        async with session.SessionLocal() as db:
            row = SavedMemory(id=f"{persona}-{quote[:4]}", user_id=user_id, persona=persona, kind="preference",
                              content=quote, is_shared=shared, created_at=utcnow(),
                              expires_at=utcnow().replace(year=utcnow().year + 1))
            db.add(row)
            await db.commit()
            return row.id
    return client.portal.call(save)


@pytest.mark.parametrize("persona", ["partner", "kiara", "aditya"])
def test_partner_saved_details_need_an_adult_profile(local_client, fake_models, persona):
    with local_client() as client:
        memory_id = add_detail(client, "integration-user", get_character(persona).history_key, "I like jasmine tea", False)
        assert client.get("/memories", params={"persona": persona}).status_code == 403
        assert client.put("/profile", json=MINOR).status_code == 200
        assert client.get("/memories", params={"persona": persona}).status_code == 403
        assert client.put(f"/memories/{memory_id}/sharing", json={"persona": persona, "shared": True}).status_code == 403
        # Removing your own data is always allowed.
        assert client.request("DELETE", f"/memories/{memory_id}", json={"persona": persona}).status_code == 200
        assert client.put("/profile", json=ADULT).status_code == 200
        assert client.get("/memories", params={"persona": persona}).status_code == 200


def test_shared_partner_details_never_reach_other_companions_of_a_minor(local_client, fake_models):
    with local_client() as client:
        add_detail(client, "integration-user", "partner", "I love long walks at dusk", True)
        add_detail(client, "integration-user", "friend", "I love cricket on weekends", True)

        async def recall(exclude):
            async with session.SessionLocal() as db:
                return [item["quote"] for item in await retrieve(db, "integration-user", "parent", "love", exclude)]

        assert sorted(client.portal.call(recall, ())) == ["I love cricket on weekends", "I love long walks at dusk"]
        assert client.portal.call(recall, ("aditya", "partner")) == ["I love cricket on weekends"]
        assert client.put("/profile", json=MINOR).status_code == 200
        client.post("/chat", json={"persona": "parent", "message": "I love weekends", "save_details": True})
        prompt = system_prompt(fake_models["chat"])
        assert "cricket" in prompt and "long walks" not in prompt


# Characters ---------------------------------------------------------------------

def test_all_nine_characters_have_separate_threads_prompts_and_voice_settings(local_client, fake_models, monkeypatch):
    assert len(CHARACTERS) == 9
    assert len({character.history_key for character in CHARACTERS.values()}) == 9
    assert {key: CHARACTERS[key].history_key for key in ("aarav", "ananya", "maa", "kabir", "kiara")} == {
        "aarav": "friend", "ananya": "sibling", "maa": "parent", "kabir": "counsellor", "kiara": "partner"}
    assert len({(c.voice_stability, c.voice_speed, c.gender) for c in CHARACTERS.values()}) > 1
    with local_client() as client:
        assert client.put("/profile", json=ADULT).status_code == 200
        for key, character in CHARACTERS.items():
            reply = f"{character.name} here."
            fake_models["chat"].invoke.return_value = turn_message(reply)
            assert client.post("/chat", json={"persona": key, "message": f"Hello {key}"}).status_code == 200
            assert f"You are {character.name}," in system_prompt(fake_models["chat"])
        for key, character in CHARACTERS.items():
            messages = stored(client, f"integration-user:{character.history_key}")["messages"]
            assert [m.content for m in messages] == [f"Hello {key}", f"{character.name} here."]


@pytest.mark.parametrize("legacy,character", [("friend", "aarav"), ("sibling", "ananya"), ("parent", "maa"),
                                               ("counsellor", "kabir"), ("partner", "kiara")])
def test_legacy_persona_aliases_share_the_default_characters_history(local_client, fake_models, legacy, character):
    with local_client() as client:
        assert client.put("/profile", json=ADULT).status_code == 200
        client.post("/chat", json={"persona": legacy, "message": "First"})
        client.post("/chat", json={"persona": character, "message": "Second"})
        humans = [m.content for m in stored(client, f"integration-user:{legacy}")["messages"] if m.type == "human"]
    assert humans == ["First", "Second"]


# Multi-turn context ---------------------------------------------------------------

def test_context_trail_and_brief_replies_carry_across_turns(local_client, fake_models):
    with local_client() as client:
        fake_models["chat"].invoke.return_value = turn_message("Aaj ka din bhaari tha na? Kya hua?", emotion="sadness",
                                                               topic="tiring office day", language="hinglish")
        client.post("/chat", json={"persona": "friend", "message": "Aaj office mein bahut bura din tha yaar"})
        fake_models["chat"].invoke.return_value = turn_message("Hmm, samajh sakta hoon.", language="hinglish")
        client.post("/chat", json={"persona": "friend", "message": "hmm"})
        prompt = system_prompt(fake_models["chat"])
        assert "Tentative context from your earlier turns" in prompt
        assert "tiring office day" in prompt
        assert "The latest message is brief" in prompt
        assert "Roman-script Hinglish" in prompt
        assert "Aaj ka din bhaari" in prompt  # recent opening listed to avoid repeating it
        trail = stored(client, "integration-user:friend")["context_trail"]
        assert [item["topic"] for item in trail] == ["tiring office day", "exams"]
        assert all(set(item) == {"emotion", "intensity", "intent", "strategy", "topic"} for item in trail)


def test_context_trail_keeps_the_last_three_turns(local_client, fake_models):
    with local_client() as client:
        for index in range(5):
            fake_models["chat"].invoke.return_value = turn_message(f"Reply number {index} is here.", topic=f"topic {index}")
            client.post("/chat", json={"persona": "friend", "message": f"Message {index}"})
        trail = stored(client, "integration-user:friend")["context_trail"]
    assert [item["topic"] for item in trail] == ["topic 2", "topic 3", "topic 4"]


# Metrics -------------------------------------------------------------------------

def test_metrics_endpoint_is_disabled_without_a_token(local_client):
    with local_client() as client:
        assert client.get("/internal/metrics").status_code == 404


def test_metrics_report_latency_retries_fallbacks_tokens_and_cost_without_content(local_client, fake_models, monkeypatch):
    monkeypatch.setattr(settings, "metrics_token", "operator-token-for-tests")
    monkeypatch.setattr(settings, "cost_groq_input_per_million", 0.15)
    monkeypatch.setattr(settings, "cost_groq_output_per_million", 0.6)
    reply = turn_message("Exams sound heavy right now.")
    reply.usage_metadata = {"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100}
    generic = turn_message("Your feelings are valid.")
    generic.usage_metadata = {"input_tokens": 900, "output_tokens": 20, "total_tokens": 920}
    fake_models["chat"].invoke.side_effect = [reply, generic, generic]
    with local_client() as client:
        client.post("/chat", json={"persona": "friend", "message": "Secret exam worries", "turn_id": TURN})
        client.post("/chat", json={"persona": "friend", "message": "Secret exam worries", "turn_id": TURN})
        client.post("/chat", json={"persona": "parent", "message": "Private family thing"})
        client.post("/chat", json={"persona": "sibling", "message": "I want to die"})
        assert client.get("/internal/metrics").status_code == 401
        assert client.get("/internal/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
        response = client.get("/internal/metrics", headers={"Authorization": "Bearer operator-token-for-tests"})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    body = response.json()
    assert body["turns"] == 4
    assert body["outcomes"] == {"answered": 1, "replayed": 1, "fallback": 1, "crisis": 1}
    assert body["provider_calls"] == 3 and body["checker_retries"] == 2
    assert body["fallbacks"] == 1 and body["fallback_rate"] == 0.5
    assert body["local_crisis_replies"] == 1
    assert body["tokens"] == {"input": 2800, "output": 140, "total": 2940}
    assert body["latency_ms"]["samples"] == 4 and body["latency_ms"]["p95"] is not None
    assert body["estimated_cost_usd"]["groq_chat"] == pytest.approx((2800 * 0.15 + 140 * 0.6) / 1_000_000, abs=1e-6)
    assert body["estimated_cost_usd"]["elevenlabs_speech"] is None
    text = json.dumps(body)
    assert "Secret" not in text and "Private" not in text and "die" not in text


def test_salvaged_metadata_keeps_the_reply_and_is_counted(local_client, fake_models, monkeypatch):
    monkeypatch.setattr(settings, "metrics_token", "operator-token-for-tests")
    fake_models["chat"].invoke.return_value = AIMessage(json.dumps({
        "reply": "That match sounds like it really stung.", "crisis": False, "emotion": "gutted",
        "intensity": 4, "intent": "venting", "topic": "lost match", "strategy": "reflection", "notes": "extra"}))
    with local_client() as client:
        response = client.post("/chat", json={"persona": "friend", "message": "We lost the final"})
        assert response.json()["reply"] == "That match sounds like it really stung."
        state = stored(client, "integration-user:friend")
        assert state["emotion"] == "neutral" and state["intent"] == "venting" and state["salvaged_output"] is True
        body = client.get("/internal/metrics", headers={"Authorization": "Bearer operator-token-for-tests"}).json()
    assert body["salvaged_outputs"] == 1 and body["fallbacks"] == 0


def test_conflicts_and_failures_are_counted(local_client, fake_models, monkeypatch):
    monkeypatch.setattr(settings, "metrics_token", "operator-token-for-tests")
    fake_models["chat"].invoke.side_effect = APITimeoutError(request=httpx.Request("POST", "https://api.groq.com"))
    with local_client() as client:
        assert client.post("/chat", json={"persona": "friend", "message": "Hi"}).status_code == 504
        turns._active_threads.add("integration-user:parent")
        assert client.post("/chat", json={"persona": "parent", "message": "Hi"}).status_code == 409
        body = client.get("/internal/metrics", headers={"Authorization": "Bearer operator-token-for-tests"}).json()
    assert body["outcomes"] == {"failed:provider_timeout": 1, "conflict": 1}
    assert body["conflicts"] == 1


def test_user_messages_helper_replaces_only_matching_unanswered_turns():
    stored_messages = [HumanMessage("a", id="turn-aaaaaaaa"), HumanMessage("b", id="turn-bbbbbbbb"), AIMessage("B")]
    added = turns.user_messages("a", "aaaaaaaa", stored_messages)
    assert [type(m).__name__ for m in added] == ["RemoveMessage", "HumanMessage"]
    assert added[1].id.startswith("turn-aaaaaaaa.")
    assert turns.find_answer(stored_messages, "aaaaaaaa") is None
    assert turns.find_answer(stored_messages, "bbbbbbbb").reply == "B"
    assert [m.id for m in turns.user_messages("c", "cccccccc", stored_messages)] == ["turn-cccccccc"]
    assert not (turns.user_messages("d", "", stored_messages)[0].id or "").startswith("turn-")
