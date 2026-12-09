from elevenlabs import AsyncElevenLabs, VoiceSettings

from app.config import settings
from app.voice.delivery import spoken_text

async def synthesize(text: str, voice_id: str="", *, delivery: dict | None = None) -> bytes:
  # generic stock voices only, never a clone of a real person
  client= AsyncElevenLabs(api_key=settings.elevenlabs_api_key, timeout=settings.tts_timeout_seconds)
  # Bounded retries; the SDK otherwise retries twice with a 240-second timeout.
  options = {"request_options": {"max_retries": settings.provider_max_retries,
                                 "timeout_in_seconds": int(settings.tts_timeout_seconds)}}
  if delivery:
    supported = delivery if settings.tts_model == "eleven_multilingual_v2" else {
      key: value for key, value in delivery.items() if key in {"stability", "similarity_boost"}
    }
    options["voice_settings"] = VoiceSettings(**supported)
  stream= client.text_to_speech.convert(
    voice_id=voice_id or settings.default_voice_id,
    text=spoken_text(text),
    model_id=settings.tts_model,
    output_format="mp3_44100_128",
    **options,
  )
  return b"".join([chunk async for chunk in stream])
