"""Speech and the Voice Lounge are switched off for the first release (TTS_ENABLED, VOICE_LOUNGE_ENABLED).

With both off, voice notes are still transcribed and answered in text, no companion offers or promises a
spoken reply, Relax offers no narration, and nothing is synthesised or charged to the speech budget. Each
switch turns back on only what it controls. The tests set the switches themselves, so they pass whether the
suite runs with them off (the default) or on.
"""
import base64
from unittest.mock import AsyncMock

import httpx
import pytest
from groq import APITimeoutError

from tests.conftest import turn_message
from app.api import chat
from app.config import Settings, settings
from app.services import relax_stories

COMPANIONS = ("aarav", "meera", "arjun", "ananya", "papa", "maa", "kabir", "aditya", "kiara")
NOTE = {"audio": ("note.webm", b"recorded-audio", "audio/webm")}
ADULT = {"preferred_name": "Asha", "age": 30, "preferred_language": "english"}
TEEN = {"preferred_name": "Asha", "age": 16, "preferred_language": "english"}
TEXT_ONLY = "Spoken replies are turned off in this app, so you reply in text only."


@pytest.fixture
def configured(monkeypatch):
    """A server with an ElevenLabs key and a voice for every companion: only the switches keep it quiet."""
    monkeypatch.setattr(settings, "elevenlabs_api_key", "test-key")
    monkeypatch.setattr(settings, "default_voice_id", "stock-default")
    monkeypatch.setattr(settings, "character_voice_ids", {key: f"{key}-voice" for key in COMPANIONS})
    monkeypatch.setattr(settings, "tts_enabled", False)
    monkeypatch.setattr(settings, "voice_lounge_enabled", False)
    speak, narrate = AsyncMock(return_value=b"voice-audio"), AsyncMock(return_value=b"mp3-bytes")
    monkeypatch.setattr(chat, "synthesize", speak)
    monkeypatch.setattr(relax_stories, "synthesize", narrate)
    relax_stories._audio.clear()
    yield {"speak": speak, "narrate": narrate}
    relax_stories._audio.clear()


def characters(client) -> dict:
    return {character["key"]: character for category in client.get("/personas").json()
            for character in category["characters"]}


def used(client, metric: str) -> int:
    return next(meter["used"] for meter in client.get("/usage").json()["meters"] if meter["metric"] == metric)


def prompt_text(fake_models) -> str:
    return "\n".join(str(message.content) for message in fake_models["chat"].invoke.call_args.args[0])


def test_speech_and_the_voice_lounge_are_off_unless_configured(monkeypatch):
    monkeypatch.delenv("TTS_ENABLED", raising=False)
    monkeypatch.delenv("VOICE_LOUNGE_ENABLED", raising=False)
    shipped = Settings(_env_file=None)
    assert shipped.tts_enabled is False and shipped.voice_lounge_enabled is False
    monkeypatch.setenv("TTS_ENABLED", "true")
    monkeypatch.setenv("VOICE_LOUNGE_ENABLED", "true")
    restored = Settings(_env_file=None)
    assert restored.tts_enabled is True and restored.voice_lounge_enabled is True


def test_with_speech_off_no_companion_offers_or_promises_a_spoken_reply(local_client, fake_models, configured,
                                                                         monkeypatch):
    monkeypatch.setattr("app.graph.nodes.voice_decision.random.random", lambda: 0.0)
    with local_client() as client:
        listed = characters(client)
        assert {key: (listed[key]["voice_enabled"], listed[key]["lounge_voices"]) for key in COMPANIONS} \
            == {key: (False, []) for key in COMPANIONS}
        assert "-voice" not in str(listed) and "stock-default" not in str(listed)
        for persona in ("aarav", "kabir"):
            # An occasional comfort reply (the random roll always passes) and an explicit request.
            occasional = client.post("/chat", json={"persona": persona, "message": "Exams worry me"})
            assert occasional.status_code == 200 and occasional.json()["audio_b64"] is None
            asked = client.post("/chat", json={"persona": persona, "message": "Send me a voice note"})
            assert asked.status_code == 200 and asked.json()["audio_b64"] is None
            prompt = prompt_text(fake_models)
            assert TEXT_ONLY in prompt
            assert "supports voice notes" not in prompt and "responds in text only" not in prompt
        assert used(client, "tts_characters") == 0
    configured["speak"].assert_not_awaited()


def test_with_speech_off_a_voice_note_is_still_transcribed_and_answered_in_text(local_client, fake_models,
                                                                                configured, monkeypatch):
    transcribe = AsyncMock(return_value="Send me a voice note about my exams")
    monkeypatch.setattr(chat, "transcribe", transcribe)
    monkeypatch.setattr("app.graph.nodes.voice_decision.random.random", lambda: 0.0)
    with local_client() as client:
        for mode in ("auto", "companion", "default", "text"):
            response = client.post("/chat/voice", data={"persona": "aarav", "voice_mode": mode}, files=NOTE)
            assert response.status_code == 200, mode
            body = response.json()
            assert body["transcript"] == "Send me a voice note about my exams"
            assert body["reply"] and body["audio_b64"] is None
        assert used(client, "voice_notes") == 4 and used(client, "tts_characters") == 0
    assert transcribe.await_count == 4
    configured["speak"].assert_not_awaited()


def test_turning_speech_on_restores_spoken_replies_without_the_voice_lounge(local_client, fake_models, configured,
                                                                             monkeypatch):
    monkeypatch.setattr(settings, "tts_enabled", True)
    transcribe = AsyncMock(return_value="Hello from the lounge")
    monkeypatch.setattr(chat, "transcribe", transcribe)
    with local_client() as client:
        listed = characters(client)
        assert listed["aarav"]["voice_enabled"] is True and listed["aarav"]["lounge_voices"] == []
        # A Voice Lounge voice choice from an old page is answered in text while the lounge is off.
        lounge = client.post("/chat/voice", data={"persona": "aarav", "voice_mode": "companion",
                                                  "voice_replies": "false"}, files=NOTE)
        assert lounge.status_code == 200 and lounge.json()["audio_b64"] is None
        configured["speak"].assert_not_awaited()
        # A voice note in Chats that asks for a spoken reply gets one, in the companion's own voice.
        transcribe.return_value = "Send me a voice note"
        fake_models["chat"].invoke.return_value = turn_message("Of course. What would you like to talk about?",
                                                               intent="casual")
        spoken = client.post("/chat/voice", data={"persona": "aarav", "voice_replies": "false"}, files=NOTE)
        assert base64.b64decode(spoken.json()["audio_b64"]) == b"voice-audio"
        assert configured["speak"].await_args.args[1] == "aarav-voice"
        assert "supports voice notes" in prompt_text(fake_models)
        monkeypatch.setattr(settings, "voice_lounge_enabled", True)
        assert characters(client)["aarav"]["lounge_voices"] == ["companion", "default"]


def test_with_speech_off_relax_offers_no_narration_and_partner_rules_still_apply(local_client, configured,
                                                                                  monkeypatch):
    with local_client() as client:
        client.put("/profile", json=ADULT)
        assert client.get("/relax/stories").json()["narration"] is False
        for body in ({"story": "paper-boat"}, {"story": "paper-boat", "companion": "maa"},
                     {"story": "rainy-library", "language": "hindi"}):
            response = client.post("/relax/narration", json=body)
            assert response.status_code == 503 and response.json()["code"] == "narration_unavailable"
        client.put("/profile", json=TEEN)
        assert client.post("/relax/narration", json={"story": "paper-boat", "companion": "kiara"}).status_code == 403
        assert used(client, "tts_characters") == 0
        configured["narrate"].assert_not_awaited()

        monkeypatch.setattr(settings, "tts_enabled", True)
        client.put("/profile", json=ADULT)
        assert client.get("/relax/stories").json()["narration"] is True
        read = client.post("/relax/narration", json={"story": "paper-boat", "companion": "maa"})
        assert read.status_code == 200 and read.json()["voice"] == "companion"
    assert configured["narrate"].await_args.args[1] == "maa-voice"


@pytest.mark.parametrize("speech, lounge", [(False, False), (True, False), (False, True), (True, True)])
def test_each_switch_turns_on_only_what_it_controls(local_client, fake_models, configured, monkeypatch, speech, lounge):
    # The release (off, off), companion voice notes in Chats (on, off), a lounge switched on without speech
    # (off, on), and the Voice Lounge restored (on, on).
    monkeypatch.setattr(settings, "tts_enabled", speech)
    monkeypatch.setattr(settings, "voice_lounge_enabled", lounge)
    monkeypatch.setattr(chat, "transcribe", AsyncMock(return_value="Send me a voice note"))
    fake_models["chat"].invoke.return_value = turn_message("Of course. What would you like to talk about?",
                                                           intent="casual")
    with local_client() as client:
        client.put("/profile", json=ADULT)
        meera = characters(client)["meera"]
        assert meera["voice_enabled"] is speech
        assert meera["lounge_voices"] == (["companion", "default"] if speech and lounge else [])
        in_chats = client.post("/chat/voice", data={"persona": "meera"}, files=NOTE).json()
        in_lounge = client.post("/chat/voice", data={"persona": "meera", "voice_mode": "companion"}, files=NOTE).json()
        assert in_chats["transcript"] == in_lounge["transcript"] == "Send me a voice note"
        assert (in_chats["audio_b64"] is not None) is speech
        assert (in_lounge["audio_b64"] is not None) is (speech and lounge)
        assert client.get("/relax/stories").json()["narration"] is speech
        assert client.post("/relax/narration", json={"story": "paper-boat"}).status_code == (200 if speech else 503)
        assert used(client, "voice_notes") == 2
        assert (used(client, "tts_characters") > 0) is speech
    assert configured["speak"].await_count == int(speech) + int(speech and lounge)
    assert configured["narrate"].await_count == int(speech)


def test_with_speech_off_retries_and_replays_of_a_voice_request_synthesise_nothing(local_client, fake_models,
                                                                                    configured, monkeypatch):
    timeout = APITimeoutError(request=httpx.Request("POST", "https://api.groq.com"))
    fake_models["chat"].invoke.side_effect = [timeout, turn_message("Here you go.", intent="casual"),
                                              turn_message("Of course.", intent="casual")]
    monkeypatch.setattr(chat, "transcribe", AsyncMock(return_value="Send me a voice note"))
    asked = {"persona": "aarav", "message": "Send me a voice note", "voice_replies": True,
             "turn_id": "4b1d7e2a-0c3f-4a5b-9e8d-7f6a5b4c3d2e"}
    note = {"persona": "aarav", "voice_mode": "companion", "voice_replies": "true",
            "turn_id": "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d"}
    with local_client() as client:
        assert client.post("/chat", json=asked).status_code == 504
        retried = client.post("/chat", json=asked).json()
        replayed = client.post("/chat", json=asked).json()
        assert (retried["replayed"], replayed["replayed"]) == (False, True)
        first_note = client.post("/chat/voice", data=note, files=NOTE).json()
        again = client.post("/chat/voice", data=note, files=NOTE).json()
        assert (first_note["replayed"], again["replayed"]) == (False, True)
        assert [body["audio_b64"] for body in (retried, replayed, first_note, again)] == [None] * 4
        assert used(client, "tts_characters") == 0
    configured["speak"].assert_not_awaited()
