import re

from langchain_core.messages import AIMessage
from langgraph.runtime import Runtime

from app.config import settings
from app.graph.state import ChatState
from app.personas.registry import render_prompt
from app.graph.context import TurnContext, latest_user_text, previous_user_texts, reply_language
from app.services.turns import CRISIS_METADATA

# Quick first pass so the obvious cases never depend on an API call.
# The combined assessment/reply call catches indirect signals after this pass.
CRISIS_PATTERNS = re.compile(
  r"\b(suicid\w*|kill myself|end my life|want to die|self[- ]harm|hurt myself|"
  r"khudkushi|aatmahatya|marna chahta|marna chahti|jeena nahi chahta|jeena nahi chahti)\b"
  r"|(?:आत्महत्या|खुदकुशी|ख़ुदकुशी|मरना चाहत[ाी]|जीना नहीं चाहत[ाी]|खुद को मार)",
  re.IGNORECASE,
)

def looks_like_crisis(text: str)-> bool:
  return bool(CRISIS_PATTERNS.search(text))

def safety_check(state: ChatState)->dict:
  return {"crisis": looks_like_crisis(latest_user_text(state))}

def crisis_reply(state: ChatState, runtime: Runtime[TurnContext])-> dict:
  # Fixed text on purpose. No persona, no LLM, no voice note.
  context = runtime.context or TurnContext()
  language = reply_language(latest_user_text(state), context.preferred_language, previous_user_texts(state, context))
  name = "crisis_reply" if language == "english" else f"crisis_reply_{language}"
  text= render_prompt(name,helpline=settings.helpline)
  # Tagged so a retried request can recover the reply with its crisis styling.
  return {"messages":[AIMessage(text, response_metadata={CRISIS_METADATA: True})],"draft":"",
          "memory_candidates":[], "crisis":True, "send_as_voice":False}
