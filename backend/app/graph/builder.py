from langgraph.graph import StateGraph, START, END

from app.graph.nodes.checker import check_reply, route_after_check
from app.graph.nodes.respond import fallback, finalize, respond
from app.graph.nodes.safety import crisis_reply, safety_check
from app.graph.nodes.understand import understand
from app.graph.nodes.voice_decision import decide_voice
from app.graph.state import ChatState

def route_after_safety(state: ChatState) -> str:
  return "crisis" if state.get("crisis") else "understand"

def build_graph(checkpointer= None):
  g= StateGraph(ChatState)
  
  g.add_node("safety",safety_check)
  g.add_node("crisis",crisis_reply)
  g.add_node("understand",understand)
  g.add_node("respond",respond)
  g.add_node("check",check_reply)
  g.add_node("finalize",finalize)
  g.add_node("fallback",fallback)
  g.add_node("voice",decide_voice)
  
  g.add_edge(START,"safety")
  g.add_conditional_edges("safety",route_after_safety,["crisis","understand"])
  g.add_edge("crisis",END)
  
  g.add_edge("understand","respond")
  g.add_edge("respond","check")
  g.add_conditional_edges("check",route_after_check,["respond","finalize","fallback"])
  
  g.add_edge("finalize","voice")
  g.add_edge("voice",END)
  g.add_edge("fallback",END)
  
  return g.compile(checkpointer=checkpointer)
