"""Coordinate turns within one conversation thread.

* One turn at a time per thread. A second request for a thread whose turn is
  still running gets 409 `turn_in_progress`, so replies cannot interleave or
  reach the checkpoint out of order. The guard is per process: deployments with
  several workers keep the client-side single-pending-turn rule as the primary
  protection (see docs/DECISIONS.md).
* Idempotent retries for saved conversations. The user message is stored with an
  id derived from the client's `turn_id`. A retry with the same id returns the
  reply already in the checkpoint instead of generating and billing a second one.
  A retry of a turn that failed before answering replaces the unanswered message.
* Idempotent retries for conversations that aren't saved. `RecentAnswers` keeps an
  answer in memory for a minute or two, in case the same turn is sent again.
"""
import time
import weakref
from collections import OrderedDict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import uuid4

from langchain_core.messages import BaseMessage, HumanMessage, RemoveMessage

from app.core.errors import ConflictError

CRISIS_METADATA = "saathi_crisis"
_active_threads: set[str] = set()


def thread_id_for(user_id: str, history_key: str, conversation_id: str = "") -> str:
  thread_id = f"{user_id}:{history_key}"
  return f"{thread_id}:{conversation_id}" if conversation_id else thread_id


@asynccontextmanager
async def exclusive_turn(thread_id: str) -> AsyncIterator[None]:
  # The event loop runs this check and the add without yielding, so it is atomic per process.
  if thread_id in _active_threads:
    raise ConflictError("Your previous message in this conversation is still being answered.",
                        code="turn_in_progress", headers={"Retry-After": "2"})
  _active_threads.add(thread_id)
  try:
    yield
  finally:
    _active_threads.discard(thread_id)


def message_id(turn_id: str) -> str:
  return f"turn-{turn_id}"


def belongs_to(message: BaseMessage, turn_id: str) -> bool:
  base = message_id(turn_id)
  return message.type == "human" and bool(message.id) and (message.id == base or message.id.startswith(base + "."))


@dataclass(frozen=True)
class AnsweredTurn:
  reply: str
  crisis: bool
  user_text: str


async def stored_messages(graph, thread_id: str) -> list[BaseMessage]:
  snapshot = await graph.aget_state({"configurable": {"thread_id": thread_id}})
  return list((snapshot.values or {}).get("messages", []))


def find_answer(messages: list[BaseMessage], turn_id: str) -> AnsweredTurn | None:
  """The reply that directly followed this turn's user message, if any."""
  for index, message in enumerate(messages):
    if belongs_to(message, turn_id) and index + 1 < len(messages) and messages[index + 1].type == "ai":
      answer = messages[index + 1]
      if isinstance(answer.content, str) and isinstance(message.content, str):
        return AnsweredTurn(answer.content, bool(answer.response_metadata.get(CRISIS_METADATA)), message.content)
  return None


def user_messages(text: str, turn_id: str, stored: list[BaseMessage]) -> list[BaseMessage]:
  """Messages to add for this turn, replacing an unanswered attempt with the same turn id."""
  if not turn_id:
    return [HumanMessage(text)]
  earlier = [RemoveMessage(id=message.id) for message in stored if belongs_to(message, turn_id)]
  # A fresh id appends the retry after any later messages instead of reusing the old position.
  new_id = message_id(turn_id) + (f".{uuid4().hex[:8]}" if earlier else "")
  return [*earlier, HumanMessage(text, id=new_id)]


_recent_answers: "weakref.WeakSet[RecentAnswers]" = weakref.WeakSet()


def forget_threads(prefix: str) -> None:
  """Drop every kept answer whose thread starts with `prefix`, such as an account being deleted (`<id>:`)."""
  for answers in list(_recent_answers):
    answers.forget(prefix)


class RecentAnswers:
  """Answers by (thread, turn), for a short while. Memory only: never written down or logged."""

  def __init__(self, seconds: float = 120, size: int = 500):
    self.seconds, self.size = seconds, size
    self._answers: OrderedDict[tuple[str, str], tuple[float, object]] = OrderedDict()
    _recent_answers.add(self)

  def forget(self, prefix: str) -> None:
    for key in [key for key in self._answers if key[0].startswith(prefix)]:
      del self._answers[key]

  def find(self, thread_id: str, turn_id: str):
    self._drop_old()
    _, answer = self._answers.get((thread_id, turn_id), (0, None))
    return answer

  def keep(self, thread_id: str, turn_id: str, answer) -> None:
    if not turn_id:
      return
    self._drop_old()
    self._answers[thread_id, turn_id] = (time.monotonic(), answer)
    while len(self._answers) > self.size:
      self._answers.popitem(last=False)

  def clear(self) -> None:
    self._answers.clear()

  def _drop_old(self) -> None:
    oldest = time.monotonic() - self.seconds
    while self._answers and next(iter(self._answers.values()))[0] < oldest:
      self._answers.popitem(last=False)
