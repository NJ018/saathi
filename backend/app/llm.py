import logging
import threading
import time
from contextvars import ContextVar
from functools import lru_cache

import groq
from langchain_groq import ChatGroq

from app.config import settings
from app.core.logging import log_event

logger = logging.getLogger(__name__)
SPEND_ALERT_SECONDS = 60
_spend_alert = {"at": float("-inf")}
_spend_alert_lock = threading.Lock()

# Groq's answer once the organisation's spend limit is reached (docs/DEPLOYMENT.md#provider-spend-limit).
SPEND_BLOCKED = "blocked_api_access"


def provider_error_code(error: BaseException) -> str | None:
  """The provider's own error code from an SDK error's body, if it gave one. Never the body itself."""
  body = getattr(error, "body", None)
  detail = body.get("error", body) if isinstance(body, dict) else None
  code = detail.get("code") if isinstance(detail, dict) else None
  return code if isinstance(code, str) else None


def spend_blocked(error: BaseException) -> bool:
  """True when `error` is the spend limit's block. Then the operator is told, with a CRITICAL
  `provider_spend_blocked` log line at most once a minute, wherever the failure was caught."""
  if provider_error_code(error) != SPEND_BLOCKED:
    return False
  with _spend_alert_lock:
    now = time.monotonic()
    alert = now - _spend_alert["at"] >= SPEND_ALERT_SECONDS
    if alert:
      _spend_alert["at"] = now
  if alert:
    log_event(logger, "provider_spend_blocked", level=logging.CRITICAL, provider="Groq")
  return True


def reset_spend_alert() -> None:
  """Tests only."""
  _spend_alert["at"] = float("-inf")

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
