from functools import lru_cache

from langchain_groq import ChatGroq

from app.config import settings

def reasoning_options(model: str)-> dict:
  if not model.startswith("openai/gpt-oss-"):
    return {}
  return {"reasoning_effort": "low", "model_kwargs": {"include_reasoning": False}}

@lru_cache
def chat_model()-> ChatGroq:
  # Bounded per-call timeout and retries (the SDK retries 408/409/429/5xx and connection errors).
  return ChatGroq(model=settings.chat_model, api_key=settings.groq_api_key,
                  temperature=0.8, max_tokens=settings.max_turn_output_tokens,
                  timeout=settings.groq_timeout_seconds, max_retries=settings.provider_max_retries,
                  **reasoning_options(settings.chat_model))

@lru_cache
def judge_model()-> ChatGroq:
  # small and deterministic, used for classification and checking
  return ChatGroq(model=settings.judge_model, api_key=settings.groq_api_key, temperature=0,
                  timeout=settings.groq_timeout_seconds, max_retries=settings.provider_max_retries)

@lru_cache
def guard_model()-> ChatGroq:
  # Safety checks. The short timeout keeps a turn that has already failed twice inside the client's wait.
  return ChatGroq(model=settings.guard_model, api_key=settings.groq_api_key, temperature=0, max_tokens=1024,
                  timeout=min(10, settings.groq_timeout_seconds), max_retries=settings.provider_max_retries,
                  **reasoning_options(settings.guard_model))
