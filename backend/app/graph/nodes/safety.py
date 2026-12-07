import re

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.config import settings
from app.graph.state import ChatState
from app.llm import judge_model
from app.personas.registry import load_prompt, render_prompt

# Quick first pass so the obvious cases never depend on an API call.
# The LLM classifier below catches what this misses.
CRISIS_PATTERNS = re.compile(
  r"\b(suicid\w*|kill myself|end my life|want to die|self[- ]harm|hurt myself|"
  r"khudkushi|aatmahatya|marna chahta|marna chahti|jeena nahi chahta|jeena nahi chahti)\b"
  r"|(?:आत्महत्या|खुदकुशी|ख़ुदकुशी|मरना चाहत[ाी]|जीना नहीं चाहत[ाी]|खुद को मार)",
  re.IGNORECASE,
)

def looks_like_crisis(text: str)-> bool:
  return bool(CRISIS_PATTERNS.search(text))

def safety_check(state: ChatState)->dict:
  text= state["messages"][-1].content
  if looks_like_crisis(text):
    return {"crisis":True}
  
  verdict= judge_model().invoke(
    [SystemMessage(load_prompt("crisis_classifier")), HumanMessage(text)]
  ).content
  # An unclear verdict should take the conservative route, as the prompt requires.
  return {"crisis":verdict.strip().upper() != "OK"}

def crisis_reply(state: ChatState)-> dict:
  # Fixed text on purpose. No persona, no LLM, no voice note.
  text= render_prompt("crisis_reply",helpline=settings.helpline)
  return {"messages":[AIMessage(text)],"send_as_voice":False}
