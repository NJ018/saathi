from elevenlabs import AsyncElevenLabs

from app.config import settings

async def synthesize(text: str, voice_id: str="") -> bytes:
  # generic stock voices only, never a clone of a real person
  client= AsyncElevenLabs(api_key=settings.elevenlabs_api_key)
  stream= client.text_to_speech.convert(
    voice_id=voice_id or settings.default_voice_id,
    text=text,
    model_id=settings.tts_model,
    output_format="mp3_44100_128",
  )
  return b"".join([chunk async for chunk in stream])
