from groq import AsyncGroq

from app.config import settings

async def transcribe(filename: str, data: bytes) -> str:
  client= AsyncGroq(api_key=settings.groq_api_key)
  result= await client.audio.transcriptions.create(
    file=(filename,data),
    model=settings.stt_model,
  )
  return result.text.strip()