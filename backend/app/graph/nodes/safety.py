import re

from langchain_core.messages import AIMessage

from app.config import settings
from app.graph.state import ChatState
from app.personas.registry import render_prompt
from app.graph.context import latest_user_text, language_hint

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

def crisis_reply(state: ChatState)-> dict:
  # Fixed text on purpose. No persona, no LLM, no voice note.
  language = language_hint(latest_user_text(state))
  name = "crisis_reply" if language == "english" else f"crisis_reply_{language}"
  text= render_prompt(name,helpline=settings.helpline)
  return {"messages":[AIMessage(text)],"draft":"", "memory_candidates":[], "crisis":True, "send_as_voice":False}
