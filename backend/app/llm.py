from functools import lru_cache

from langchain_groq import ChatGroq

from app.config import settings

@lru_cache
def chat_model()-> ChatGroq:
  options = {}
  if settings.chat_model.startswith("openai/gpt-oss-"):
    options = {"reasoning_effort": "low", "model_kwargs": {"include_reasoning": False}}
  return ChatGroq(model=settings.chat_model, api_key=settings.groq_api_key,
                  temperature=0.8, max_tokens=settings.max_turn_output_tokens, **options)

@lru_cache
def judge_model()-> ChatGroq:
  # small and deterministic, used for classification and checking
  return ChatGroq(model=settings.judge_model, api_key=settings.groq_api_key, temperature=0)

