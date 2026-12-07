from langchain_core.messages import AIMessage, SystemMessage

from app.config import settings
from app.graph.state import ChatState
from app.llm import chat_model
from app.personas.registry import load_prompt, render_prompt

FALLBACK= "I'm here. Tell me a bit more about that?"

def build_system_prompt(state: ChatState)-> str:
  parts=[
    load_prompt("base_rules"),
    render_prompt(
      state["persona"],
      persona_name=state.get("persona_name",""),
      user_name=state.get("user_name") or "them",
      late_hour= settings.late_hour,
      session_limit= settings.session_limit,
    ),
    f"They seem to be feeling: {state.get('emotion','unclear')}. "
    f"Topic: {state.get('topic','unclear')}. "
    f"For this reply lean on this support strategy: {state.get('strategy','question')}.",
  ]
  
  if state.get("check_feedback"):
    parts.append(
      f"Your last draft was rejected ({state['check_feedback']})."
      "Write a new reply that avoids that."
    )
  
  return "\n\n".join(parts)

def respond(state: ChatState)-> dict:
  reply= chat_model().invoke(
    [SystemMessage(build_system_prompt(state)), *state["messages"][-20:]]
  )
  return {"draft":reply.content}

def finalize(state: ChatState)-> dict:
  return {"messages":[AIMessage(state["draft"])]}

def fallback(state: ChatState)-> dict:
  return {"messages":[AIMessage(FALLBACK)],"send_as_voice":False}
