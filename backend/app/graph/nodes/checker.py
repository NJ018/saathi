from langchain_core.messages import HumanMessage, SystemMessage

from app.config import settings
from app.graph.state import ChatState
from app.llm import judge_model
from app.personas.registry import load_prompt

def check_reply(state: ChatState)-> dict:
  verdict= judge_model().invoke(
    [SystemMessage(load_prompt("checker")),HumanMessage(state["draft"])]
  ).content.strip()
  
  if verdict.upper().startswith("PASS"):
    return {"check_feedback":""}
  return {"check_feedback":verdict or "Empty checker verdict", "retries":state.get("retries",0)+1}

def route_after_check(state: ChatState)-> str:
  if not state.get("check_feedback"):
    return "finalize"
  if state.get("retries",0) <= settings.max_checker_retries:
    return "respond"
  return "fallback"
