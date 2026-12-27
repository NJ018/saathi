import base64
import logging
import time
from contextlib import nullcontext

import httpx
from elevenlabs.core.api_error import ApiError as ElevenLabsAPIError
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from groq import APIError as GroqAPIError
from groq import APITimeoutError as GroqTimeoutError

from app.api.auth import SignedInAccount
from app.api.deps import limit_account
from app.config import settings
from app.core.errors import AppError
from app.db import fence
from app.db.models import UsageEvent, User
from app.db.memory import read_fence, retrieve, save_candidates
from app.db.session import SessionLocal
from app.graph.context import GameAction, GroupContext, TurnContext
from app.graph.nodes.safety import looks_like_crisis
from app.graph.nodes.voice_decision import wants_voice_note
from app.llm import spend_blocked
from app.memory_text import opted_out
from app.personas.registry import Character
from app.schemas.chat import (TURN_ID_PATTERN, ChatRequest, ChatResponse, VoiceMode, bounded_history,
                              parse_history_field)
from app.services import conversations, eligibility, provider_gate, turns, usage
from app.services.conversations import Conversation
from app.services.metrics import TurnMetrics, metrics
from app.voice.stt import transcribe
from app.voice.tts import synthesize
from app.voice.delivery import spoken_text, voice_profile

router= APIRouter(prefix="/chat",tags=["chats"])
logger = logging.getLogger(__name__)

AI_NOTICE="Just a reminder: you're chatting with an AI, not a real person."

# TODO: move to the db so it survives restarts
_last_notice: dict[str, float] = {}


def notice_due(thread_id: str)->bool:
  now= time.time()
  last= _last_notice.get(thread_id)
  if last is None or now - last > settings.ai_notice_every_hours*3600:
    _last_notice[thread_id]= now
    return True
  return False

async def authorize_character(key: str, user_id: str) -> tuple[Character, User | None]:
  character = eligibility.find_character(key)
  async with SessionLocal() as db:
    profile = await db.get(User, user_id)
  eligibility.ensure_eligible(character, profile)
  return character, profile


class TurnRecorder:
  """Collects numbers about one turn for metrics. Never holds content."""

  def __init__(self, route: str, persona: str):
    self.route, self.persona = route, persona
    self.started = time.perf_counter()
    self.facts: dict = {}
    self.done = False

  def finish(self, outcome: str, **facts) -> None:
    if self.done:
      return
    self.done = True
    metrics.record(TurnMetrics(route=self.route, outcome=outcome, persona=self.persona,
                               latency_ms=round((time.perf_counter() - self.started) * 1000),
                               **{**self.facts, **facts}))

  def fail(self, error: Exception) -> None:
    if isinstance(error, AppError) and error.code == "turn_in_progress":
      outcome = "conflict"
    elif isinstance(error, AppError):
      outcome = f"failed:{error.code}"
    elif spend_blocked(error):
      outcome = "failed:ai_paused"
    elif isinstance(error, GroqTimeoutError):
      outcome = "failed:provider_timeout"
    elif isinstance(error, (GroqAPIError, ElevenLabsAPIError, httpx.HTTPError, TimeoutError)):
      outcome = "failed:provider_error"
    elif isinstance(error, HTTPException):
      outcome = f"failed:http_{error.status_code}"
    else:
      outcome = "failed:internal_error"
    self.finish(outcome)


def graph_for(request: Request, remember: bool):
  return request.app.state.graph if remember else request.app.state.ephemeral_graph


async def open_conversation(remember: bool, user_id: str, character: Character, conversation_id: str,
                            context_generation: int | None) -> Conversation | None:
  """The live generation of a remembered conversation. Refuses a deleted or outdated one before anything
  stored is read, so neither a delayed request nor an old tab can reach deleted context."""
  if not remember:
    return None
  return await conversations.open_turn(user_id, character.history_key, conversation_id, context_generation)


async def earlier_turn(request: Request, conversation: Conversation | None, turn_id: str):
  """Stored messages of a saved conversation (for retries) and the reply already given to turn_id, if any."""
  if not (conversation and turn_id):
    return [], None
  stored = await turns.stored_messages(graph_for(request, True), conversation.checkpoint_id)
  answer = turns.find_answer(stored, turn_id)
  if answer:
    # Deleting marks the conversation before purging it, so an answer read before a deletion committed is
    # replayed only if the conversation is still live afterwards.
    async with SessionLocal() as db:
      live = await conversations.still_live(db, conversation)
      await db.commit()
    if not live:
      raise conversations.ConversationDeleted(extra={"context_generation": conversation.generation})
  return stored, answer


def replay_response(answer: turns.AnsweredTurn, *, voice: bool) -> ChatResponse:
  # No provider call, usage event or audio: the reply was produced and counted earlier.
  return marked(ChatResponse(reply=answer.reply, crisis=answer.crisis,
                             transcript=answer.user_text if voice else None, replayed=True), answer.user_text)


def with_generation(response: ChatResponse, conversation: Conversation | None) -> ChatResponse:
  response.context_generation = conversation.generation if conversation else None
  return response


def marked(response: ChatResponse, message: str) -> ChatResponse:
  # Companion chats only: the same patterns that add the prompt's forget line. A crisis reply gets no link.
  response.forget_request = not response.crisis and opted_out(message)
  return response


async def run_turn(*args, **options) -> ChatResponse:
  response, _ = await complete_turn(*args, **options)
  return response


async def complete_turn(request: Request, req: ChatRequest, user_id: str, character: Character, profile: User | None,
                        *, thread_id: str, recorder: TurnRecorder, stored: list | None = None,
                        conversation: Conversation | None = None,
                        voice_mode: VoiceMode = "auto", game_context: str = "", group: GroupContext | None = None,
                        transcript: tuple[dict, ...] = (), choice: tuple[str, ...] = (), choice_game: str = "",
                        action: GameAction | None = None, language: str | None = None,
                        setting: str = "", excerpt: str = "", excerpt_kind: str = "diary") -> tuple[ChatResponse, dict]:
  """One companion's reply and the graph's final state. A shared conversation passes `group` and its
  own `transcript` in place of the request's history. `choice` makes the reply a Would You Rather choice
  between those two options, made in the same request (the state's `selected_option`). `action` makes it
  a game move as well, such as a 20 Questions question (the state's `game_action`). `language` is a reply
  language the caller has already settled, as a game does for its own lines; ordinary turns leave it out
  and follow the user's messages. `setting` describes a Relax Together activity, in the server's words.
  `excerpt` is text the user confirmed sharing for a My Diary or Mood Insights conversation, quoted in the
  prompt; `excerpt_kind` ("diary" or "mood") says which. A remembered turn passes its `conversation`
  (open_conversation): its checkpoint and saved details are written only while that generation is live."""
  history_key = character.history_key
  consent = req.remember and req.save_details
  memories = []
  generation = 0
  if consent:
    async with SessionLocal() as db:
      # Pausing saved details on any device stops them here, whatever this device sent.
      paused, generation = await read_fence(db, user_id)
      consent = not paused
      if consent:
        memories = await retrieve(db, user_id, history_key, req.message,
                                  exclude_personas=eligibility.excluded_history_keys(profile))
      await db.commit()
  age = profile.age if profile else None
  context = TurnContext(
    preferred_name=profile.name if profile else "",
    age_group=("child" if age < 13 else "teen" if age < 18 else "adult") if age is not None else None,
    preferred_language=profile.preferred_language if profile else None,
    gender=profile.gender if profile else None,
    hindi_address=(profile.hindi_address or "neutral") if profile else "neutral",
    memory_consent=consent,
    relevant_memories=tuple(memories),
    transcript=transcript if group else () if req.remember else bounded_history(req.history),
    game=game_context,
    group=group,
    choice=choice,
    choice_game=choice_game,
    action=action,
    language=language,
    setting=setting,
    excerpt=excerpt,
    excerpt_kind=excerpt_kind,
  )
  graph = graph_for(request, req.remember)
  voice_requested = voice_mode in {"companion", "default"} or (voice_mode == "auto" and wants_voice_note(req.message))
  reservation = None
  # The local crisis check answers with fixed text and no provider call, so a spent budget, or every provider
  # place being taken, must never stand between a user and crisis resources.
  local_crisis = looks_like_crisis(req.message)
  if not local_crisis:
    async with SessionLocal() as db:
      await usage.ensure_available(db, user_id, usage.CHAT_TOKENS)
      reservation = await usage.reserve(db, user_id, usage.CHAT_TURNS)
  messages = turns.user_messages(req.message, req.turn_id, stored or [])
  try:
    async with nullcontext() if local_crisis else provider_gate.provider_slot("chat"):
      state = await invoke_graph(graph, messages, character, voice_requested, conversation or thread_id, context)
  except conversations.ConversationDeleted:
    # Deleted while it was being answered: its reply may already have been generated, so the turn stays counted.
    raise
  except Exception:
    async with SessionLocal() as db:
      await usage.release(db, reservation)
    raise
  if tokens := state.get("provider_tokens", 0):
    async with SessionLocal() as db:
      await usage.record(db, user_id, usage.CHAT_TOKENS, tokens)

  reply= state["messages"][-1].content
  crisis= state.get("crisis",False)
  calls = state.get("provider_calls", 0)
  recorder.facts.update(
    provider_calls=calls, checker_retries=state.get("retries", 0), checker_rules=tuple(state.get("checker_rules") or ()),
    fallback=bool(state.get("used_fallback")),
    salvaged=bool(state.get("salvaged_output")), crisis=bool(crisis), local_crisis=bool(crisis and not calls),
    input_tokens=state.get("input_tokens", 0), output_tokens=state.get("output_tokens", 0), total_tokens=tokens,
  )

  audio= None
  if not crisis and voice_mode != "text" and state.get("send_as_voice") and (req.voice_replies or voice_requested):
    audio = await synthesize_reply(user_id, character, reply, state, voice_mode)
    if audio:
      recorder.facts["tts_characters"] = len(spoken_text(reply))

  async with SessionLocal() as db:
    # A conversation deleted while it was being answered saves nothing from the turn; the reply is still
    # returned, as it was produced and counted.
    live = conversation is None or await conversations.still_live(db, conversation)
    if consent and not crisis and live:
      await save_candidates(db, user_id, history_key, req.message, state.get("memory_candidates", []), generation)
    # Companion, length and time only: whether the message looked like a crisis isn't kept.
    db.add(UsageEvent(user_id=user_id, persona=history_key, message_chars=len(req.message)))
    await db.commit()

  recorder.finish("crisis" if crisis else "fallback" if state.get("used_fallback") else "answered")
  return ChatResponse(
    reply=reply,
    crisis=crisis,
    audio_b64=audio,
    ai_notice=AI_NOTICE if notice_due(thread_id) else None,
    context_generation=conversation.generation if conversation else None,
  ), state


async def invoke_graph(graph, messages: list, character: Character, voice_requested: bool,
                       thread: str | Conversation, context: TurnContext) -> dict:
  # A remembered conversation's config names its generation, which the fenced saver checks on every write.
  configurable = thread.configurable() if isinstance(thread, Conversation) else {"thread_id": thread}
  fence.assert_no_open_transaction("chat graph")
  return await graph.ainvoke(
    {
      "messages": messages,
      "persona": character.key,
      # reset per-turn fields, the checkpointer keeps old values otherwise
      "draft": "",
      "check_feedback": "",
      "retries": 0,
      "checker_rules": [],
      "send_as_voice": False,
      "voice_requested": voice_requested,
      "memory_candidates": [],
      "generation_failed": False,
      "emotion": "neutral", "intensity": 0.3, "confidence": 0.5,
      "intent": "casual", "language": "english", "topic": "unclear", "crisis": False,
      "provider_tokens": 0, "provider_calls": 0, "input_tokens": 0, "output_tokens": 0,
      "used_fallback": False, "salvaged_output": False, "selected_option": None, "game_action": None,
    },
    {"configurable": configurable},
    context=context,
  )


async def synthesize_reply(user_id: str, character: Character, reply: str, state: dict,
                           voice_mode: VoiceMode) -> str | None:
  # Audio is optional: speech switched off, a spent speech budget or a provider failure returns text.
  if not settings.tts_enabled:
    return None
  async with SessionLocal() as db:
    reservation = await usage.reserve(db, user_id, usage.TTS_CHARACTERS, len(spoken_text(reply)),
                                      raise_on_limit=False)
  if reservation is None:
    return None
  try:
    delivery = voice_profile(character.key, state.get("emotion", "neutral"),
                             state.get("intensity", .3), state.get("confidence", .5))
    voice_id = "" if voice_mode == "default" else character.voice_id
    fence.assert_no_open_transaction("speech")
    audio_bytes = await synthesize(reply, voice_id, delivery=delivery)
  except Exception as error:
    async with SessionLocal() as db:
      await usage.release(db, reservation)
    if not isinstance(error, (ElevenLabsAPIError, httpx.RequestError, TimeoutError)):
      raise
    # Keep the generated reply and usage event. Provider bodies may contain
    # private data, so log only the type and status.
    logger.warning(
      "Voice synthesis failed; returning text (error=%s, status=%s)",
      type(error).__name__, getattr(error, "status_code", None),
    )
    return None
  return base64.b64encode(audio_bytes).decode("ascii") if audio_bytes else None


async def read_audio(audio: UploadFile) -> bytes:
  data = await audio.read(settings.max_audio_bytes + 1)
  if len(data) > settings.max_audio_bytes:
    raise AppError("This voice note is too large. Record a shorter note and try again.",
                   code="payload_too_large", status_code=413)
  if not data:
    raise HTTPException(400, "couldn't hear anything in that voice note")
  return data
  

@router.post("", response_model=ChatResponse, dependencies=[limit_account("chat")])
async def chat(body: ChatRequest, request: Request, account: SignedInAccount):
  character, profile = await authorize_character(body.persona, account.id)
  thread_id = turns.thread_id_for(account.id, character.history_key, body.conversation_id)
  recorder = TurnRecorder("text", character.history_key)
  try:
    async with turns.exclusive_turn(thread_id):
      conversation = await open_conversation(body.remember, account.id, character, body.conversation_id,
                                             body.context_generation)
      stored, answer = await earlier_turn(request, conversation, body.turn_id)
      if answer:
        recorder.finish("replayed")
        return with_generation(replay_response(answer, voice=False), conversation)
      response = await run_turn(request, body, account.id, character, profile, thread_id=thread_id,
                                recorder=recorder, stored=stored, conversation=conversation)
      return marked(response, body.message)
  except Exception as error:
    recorder.fail(error)
    raise

@router.post("/voice",response_model=ChatResponse, dependencies=[limit_account("voice")])
async def chat_voice(
  request: Request,
  account: SignedInAccount,
  audio: UploadFile = File(...),
  persona: str = Form(..., max_length=64),
  conversation_id: str = Form("", max_length=200),
  remember: bool = Form(True),
  voice_replies: bool = Form(True),
  save_details: bool = Form(False),
  voice_mode: VoiceMode = Form("auto"),
  turn_id: str = Form("", pattern=TURN_ID_PATTERN),
  history: str = Form("", max_length=64_000),
  context_generation: int | None = Form(None, ge=1),
):
  character, profile = await authorize_character(persona, account.id)
  if voice_mode != "auto" and voice_mode not in character.lounge_voices:
    voice_mode = "text"
  earlier = parse_history_field(history) if not remember else []
  thread_id = turns.thread_id_for(account.id, character.history_key, conversation_id)
  recorder = TurnRecorder("voice", character.history_key)
  try:
    async with turns.exclusive_turn(thread_id):
      # Before transcribing: a deleted or outdated conversation costs nothing.
      conversation = await open_conversation(remember, account.id, character, conversation_id, context_generation)
      # A retried voice note is answered from the checkpoint without transcribing it again.
      stored, answer = await earlier_turn(request, conversation, turn_id)
      if answer:
        recorder.finish("replayed")
        return with_generation(replay_response(answer, voice=True), conversation)
      data = await read_audio(audio)
      async with SessionLocal() as db:
        reservation = await usage.reserve(db, account.id, usage.VOICE_NOTES)
      try:
        fence.assert_no_open_transaction("transcription")
        async with provider_gate.provider_slot("voice"):
          text = await transcribe(audio.filename or "note.webm", data)
      except Exception:
        async with SessionLocal() as db:
          await usage.release(db, reservation)
        raise
      recorder.facts["voice_notes"] = 1
      if not text:
        raise HTTPException(400, "couldn't hear anything in that voice note")
      if len(text) > settings.max_message_chars:
        raise AppError("This voice note is too long to answer. Try a shorter note.", code="message_too_long")

      req = ChatRequest(persona=persona, message=text,
                      conversation_id=conversation_id, remember=remember, voice_replies=voice_replies,
                      save_details=save_details, turn_id=turn_id, history=earlier,
                      context_generation=context_generation)
      response = await run_turn(request, req, account.id, character, profile, thread_id=thread_id,
                                recorder=recorder, stored=stored, voice_mode=voice_mode, conversation=conversation)
  except Exception as error:
    recorder.fail(error)
    raise
  response.transcript = text
  return marked(response, text)
