from groq import AsyncGroq

from app.config import settings

async def transcribe(filename: str, data: bytes) -> str:
  client= AsyncGroq(api_key=settings.groq_api_key, timeout=settings.stt_timeout_seconds,
                    max_retries=settings.provider_max_retries)
  result= await client.audio.transcriptions.create(
    file=(filename,data),
    model=settings.stt_model,
  )
  return result.text.strip()