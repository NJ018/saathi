from functools import lru_cache

from langchain_groq import ChatGroq

from app.config import settings

@lru_cache
def chat_model()-> ChatGroq:
  options = {}
  if settings.chat_model.startswith("openai/gpt-oss-"):
    options = {"reasoning_effort": "low", "model_kwargs": {"include_reasoning": False}}
  # Bounded per-call timeout and retries (the SDK retries 408/409/429/5xx and connection errors).
  return ChatGroq(model=settings.chat_model, api_key=settings.groq_api_key,
                  temperature=0.8, max_tokens=settings.max_turn_output_tokens,
                  timeout=settings.groq_timeout_seconds, max_retries=settings.provider_max_retries, **options)

@lru_cache
def judge_model()-> ChatGroq:
  # small and deterministic, used for classification and checking
  return ChatGroq(model=settings.judge_model, api_key=settings.groq_api_key, temperature=0,
                  timeout=settings.groq_timeout_seconds, max_retries=settings.provider_max_retries)

