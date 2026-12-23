from contextvars import ContextVar
from functools import lru_cache

import groq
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

# Group Chats count every HTTP request they send to Groq, the SDK's own retries included, because one
# accepted message may take a regeneration and a safety check. The count lives in a context variable,
# so concurrent turns keep their own; nothing about the request's content is read.
provider_requests: ContextVar[list[int] | None] = ContextVar("provider_requests", default=None)

def _count_request(request)-> None:
  counter = provider_requests.get()
  if counter is not None:
    counter[0] += 1

def _counting_client()-> groq.DefaultHttpxClient:
  return groq.DefaultHttpxClient(event_hooks={"request": [_count_request]})

async def _count_async_request(request)-> None:
  _count_request(request)

def _counting_async_client()-> groq.DefaultAsyncHttpxClient:
  # ainvoke sends through the async client, which needs its own (awaitable) hook.
  return groq.DefaultAsyncHttpxClient(event_hooks={"request": [_count_async_request]})

@lru_cache
def group_model()-> ChatGroq:
  # One structured request writes every companion's reply to a group message.
  return ChatGroq(model=settings.chat_model, api_key=settings.groq_api_key,
                  temperature=0.8, max_tokens=settings.group_chat_reply_tokens,
                  timeout=settings.groq_timeout_seconds, max_retries=settings.provider_max_retries,
                  http_client=_counting_client(), **reasoning_options(settings.chat_model))

@lru_cache
def group_guard_model()-> ChatGroq:
  # The same safety check as guard_model, counted with the group's other requests.
  return ChatGroq(model=settings.guard_model, api_key=settings.groq_api_key, temperature=0, max_tokens=1024,
                  timeout=min(10, settings.groq_timeout_seconds), max_retries=settings.provider_max_retries,
                  http_client=_counting_client(), **reasoning_options(settings.guard_model))

# Relax Together stories: one request writes the story and one reviews it, both counted the same way.
# The service awaits them, so the async client carries the count.
@lru_cache
def story_model()-> ChatGroq:
  return ChatGroq(model=settings.chat_model, api_key=settings.groq_api_key,
                  temperature=0.9, max_tokens=settings.relax_story_output_tokens,
                  timeout=settings.groq_timeout_seconds, max_retries=settings.provider_max_retries,
                  http_client=_counting_client(), http_async_client=_counting_async_client(),
                  **reasoning_options(settings.chat_model))

@lru_cache
def story_guard_model()-> ChatGroq:
  return ChatGroq(model=settings.guard_model, api_key=settings.groq_api_key, temperature=0, max_tokens=1024,
                  timeout=min(15, settings.groq_timeout_seconds), max_retries=settings.provider_max_retries,
                  http_client=_counting_client(), http_async_client=_counting_async_client(),
                  **reasoning_options(settings.guard_model))
