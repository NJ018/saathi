from functools import lru_cache

from langchain_groq import ChatGroq

from app.config import settings

@lru_cache
def chat_model()-> ChatGroq:
  return ChatGroq(model=settings.chat_model, api_key=settings.groq_api_key, temperature=0.8)

@lru_cache
def judge_model()-> ChatGroq:
  # small and deterministic, used for classification and checking
  return ChatGroq(model=settings.judge_model, api_key=settings.groq_api_key, temperature=0)

