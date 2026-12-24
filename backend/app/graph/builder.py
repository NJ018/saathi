from langgraph.graph import StateGraph, START, END
from langgraph.runtime import get_runtime

from app.graph.context import TurnContext
from app.graph.nodes.checker import check_reply, route_after_check
from app.graph.nodes.respond import fallback, finalize, respond
from app.graph.nodes.safety import crisis_reply, guard, safety_check, screen_shared
from app.graph.nodes.voice_decision import decide_voice
from app.graph.state import ChatState

def route_after_safety(state: ChatState) -> str:
  if state.get("crisis"):
    return "crisis"
  # Text the user chose to share goes to the safety model before any reply is drafted.
  context = get_runtime(TurnContext).context
  return "screen" if context and context.excerpt else "respond"

def route_after_screen(state: ChatState) -> str:
  return "crisis" if state.get("crisis") else "respond"

def route_after_response(state: ChatState) -> str:
  return "crisis" if state.get("crisis") else "check"

def route_after_guard(state: ChatState) -> str:
  return "crisis" if state.get("crisis") else "fallback"

def build_graph(checkpointer= None):
  g= StateGraph(ChatState, context_schema=TurnContext)
  
  g.add_node("safety",safety_check)
  g.add_node("screen",screen_shared)
  g.add_node("crisis",crisis_reply)
  g.add_node("respond",respond)
  g.add_node("check",check_reply)
  g.add_node("finalize",finalize)
  g.add_node("guard",guard)
  g.add_node("fallback",fallback)
  g.add_node("voice",decide_voice)
  
  g.add_edge(START,"safety")
  g.add_conditional_edges("safety",route_after_safety,["crisis","screen","respond"])
  g.add_conditional_edges("screen",route_after_screen,["crisis","respond"])
  g.add_edge("crisis",END)
  
  g.add_conditional_edges("respond",route_after_response,["crisis","check"])
  g.add_conditional_edges("check",route_after_check,["respond","finalize","guard","fallback"])
  g.add_conditional_edges("guard",route_after_guard,["crisis","fallback"])
  
  g.add_edge("finalize","voice")
  g.add_edge("voice",END)
  g.add_edge("fallback",END)
  
  return g.compile(checkpointer=checkpointer)
