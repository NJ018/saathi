import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from app.config import Settings, settings
from app.voice import stt, tts
from app.voice.delivery import voice_profile


def test_elevenlabs_key_uses_documented_environment_variable(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    assert Settings(_env_file=None).elevenlabs_api_key == "test-key"


def test_transcription_sends_file_and_strips_text(monkeypatch):
    create = AsyncMock(return_value=SimpleNamespace(text="  a Hindi transcript  "))
    client = SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=create)))
    constructor = Mock(return_value=client)
    monkeypatch.setattr(stt, "AsyncGroq", constructor)
    assert asyncio.run(stt.transcribe("note.webm", b"audio")) == "a Hindi transcript"
    create.assert_awaited_once_with(file=("note.webm", b"audio"), model=settings.stt_model)


def test_synthesis_joins_async_chunks_and_uses_default_voice(monkeypatch):
    async def chunks():
        yield b"first"
        yield b"second"

    convert = Mock(return_value=chunks())
    constructor = Mock(return_value=SimpleNamespace(
        text_to_speech=SimpleNamespace(convert=convert)
    ))
    monkeypatch.setattr(tts, "AsyncElevenLabs", constructor)
    monkeypatch.setattr(settings, "elevenlabs_api_key", "test-key")
    monkeypatch.setattr(settings, "default_voice_id", "stock-voice")
    assert asyncio.run(tts.synthesize("Hello")) == b"firstsecond"
    constructor.assert_called_once_with(api_key="test-key", timeout=settings.tts_timeout_seconds)
    convert.assert_called_once_with(
        voice_id="stock-voice", text="Hello", model_id=settings.tts_model,
        output_format="mp3_44100_128",
        request_options={"max_retries": settings.provider_max_retries,
                         "timeout_in_seconds": int(settings.tts_timeout_seconds)},
    )


def test_synthesis_passes_supported_delivery_settings(monkeypatch):
    async def chunks():
        yield b"audio"
    convert = Mock(return_value=chunks())
    monkeypatch.setattr(tts, "AsyncElevenLabs", Mock(return_value=SimpleNamespace(text_to_speech=SimpleNamespace(convert=convert))))
    monkeypatch.setattr(settings, "tts_model", "eleven_multilingual_v2")
    profile = voice_profile("parent", "sadness", .8, .9)
    asyncio.run(tts.synthesize("I'm listening. 💛", delivery=profile))
    assert convert.call_args.kwargs["voice_settings"].speed < 1
    assert convert.call_args.kwargs["text"] == "I'm listening."


def test_other_tts_models_do_not_receive_unverified_speed_or_style_controls(monkeypatch):
    async def chunks():
        yield b"audio"
    convert = Mock(return_value=chunks())
    monkeypatch.setattr(tts, "AsyncElevenLabs", Mock(return_value=SimpleNamespace(text_to_speech=SimpleNamespace(convert=convert))))
    monkeypatch.setattr(settings, "tts_model", "eleven_v4")
    asyncio.run(tts.synthesize("Hello", delivery=voice_profile("friend")))
    assert set(convert.call_args.kwargs["voice_settings"].model_dump(exclude_none=True)) == {"stability", "similarity_boost"}
