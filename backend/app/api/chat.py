import base64
import logging
import time

import httpx
from elevenlabs.core.api_error import ApiError as ElevenLabsAPIError
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from langchain_core.messages import HumanMessage
from pydantic import BaseModel

from app.api.auth import SignedInAccount
from app.config import settings
from app.db.models import UsageEvent
from app.db.memory import retrieve, save_candidates
from app.db.session import SessionLocal
from app.graph.nodes.voice_decision import wants_voice_note
from app.personas.registry import get_persona
from app.voice.stt import transcribe
from app.voice.tts import synthesize
from app.voice.delivery import voice_profile

router= APIRouter(prefix="/chat",tags=["chats"])
logger = logging.getLogger(__name__)

AI_NOTICE="Just a reminder: you're chatting with an AI, not a real person."

# TODO: move to the db so it survives restarts
_last_notice: dict[str, float] = {}

class ChatRequest(BaseModel):
  persona: str
  message: str
  user_name: str=""
  persona_name: str=""
  is_adult: bool= False # TODO: take this from the users table once signup has an age check
  conversation_id: str = ""
  remember: bool = True
  voice_replies: bool = True
  save_details: bool = False
  
class ChatResponse(BaseModel):
  reply: str
  crisis: bool= False
  audio_b64: str | None=None
  transcript: str | None=None
  ai_notice: str | None=None
  

def notice_due(thread_id: str)->bool:
  now= time.time()
  last= _last_notice.get(thread_id)
  if last is None or now - last > settings.ai_notice_every_hours*3600:
    _last_notice[thread_id]= now
    return True
  return False

async def run_turn(request: Request, req: ChatRequest, user_id: str) -> ChatResponse:
  try:
    persona= get_persona(req.persona)
  except KeyError:
    raise HTTPException(404, "unknown persona")
  
  if persona.adults_only and not req.is_adult:
    raise HTTPException(403, "this persona is only for users 18 and older")
  
  thread_id= f"{user_id}:{persona.key}"
  if req.conversation_id:
    thread_id += f":{req.conversation_id}"
  consent = req.remember and req.save_details
  memories = []
  if consent:
    async with SessionLocal() as db:
      memories = await retrieve(db, user_id, persona.key, req.message)
      await db.commit()
  graph = request.app.state.graph if req.remember else request.app.state.ephemeral_graph
  state = await graph.ainvoke(
    {
      "messages": [HumanMessage(req.message)],
      "persona": persona.key,
      "persona_name": req.persona_name or persona.label,
      "user_name": req.user_name,
      # reset per-turn fields, the checkpointer keeps old values otherwise
      "draft": "",
      "check_feedback": "",
      "retries": 0,
      "send_as_voice": False,
      "voice_requested": wants_voice_note(req.message),
      "memory_consent": consent,
      "relevant_memories": memories,
      "memory_candidates": [],
      "generation_failed": False,
      "emotion": "neutral", "intensity": 0.3, "confidence": 0.5,
      "intent": "casual", "language": "english", "topic": "unclear", "crisis": False,
    },
    {"configurable": {"thread_id": thread_id}},
  )
  
  reply= state["messages"][-1].content
  crisis= state.get("crisis",False)
  
  audio= None
  if not crisis and state.get("send_as_voice") and (req.voice_replies or state.get("voice_requested")):
    try:
      delivery = voice_profile(persona.key, state.get("emotion", "neutral"),
                               state.get("intensity", .3), state.get("confidence", .5))
      audio_bytes = await synthesize(reply, persona.voice_id, delivery=delivery)
      if audio_bytes:
        audio = base64.b64encode(audio_bytes).decode("ascii")
    except (ElevenLabsAPIError, httpx.RequestError, TimeoutError) as error:
      # Audio is optional. Keep the generated reply and usage event on failures.
      # Provider bodies may contain private data, so log only type and status.
      logger.warning(
        "Voice synthesis failed; returning text (error=%s, status=%s)",
        type(error).__name__, getattr(error, "status_code", None),
      )
    
  async with SessionLocal() as db:
    if consent and not crisis:
      await save_candidates(db, user_id, persona.key, req.message, state.get("memory_candidates", []))
    db.add(UsageEvent(user_id=user_id, persona=persona.key,
                          message_chars=len(req.message), crisis=crisis))
    await db.commit()
    
  return ChatResponse(
    reply=reply,
    crisis=crisis,
    audio_b64=audio,
    ai_notice=AI_NOTICE if notice_due(thread_id) else None,
  )
  

@router.post("", response_model=ChatResponse)
async def chat(body: ChatRequest, request: Request, account: SignedInAccount):
  return await run_turn(request, body, account.id)

@router.post("/voice",response_model=ChatResponse)
async def chat_voice(
  request: Request,
  account: SignedInAccount,
  audio: UploadFile = File(...),
  persona: str = Form(...),
  user_name: str = Form(""),
  persona_name: str = Form(""),
  is_adult: bool = Form(False),
  conversation_id: str = Form(""),
  remember: bool = Form(True),
  voice_replies: bool = Form(True),
  save_details: bool = Form(False),
):
  text = await transcribe(audio.filename or "note.webm", await audio.read())
  if not text:
    raise HTTPException(400, "couldn't hear anything in that voice note")

  req = ChatRequest(persona=persona, message=text,
                  user_name=user_name, persona_name=persona_name, is_adult=is_adult,
                  conversation_id=conversation_id, remember=remember, voice_replies=voice_replies,
                  save_details=save_details)
  response = await run_turn(request, req, account.id)
  response.transcript = text
  return response
