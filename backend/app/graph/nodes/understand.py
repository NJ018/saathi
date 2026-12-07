from typing import Literal

from langchain_core.messages import SystemMessage
from pydantic import BaseModel, Field

from app.graph.state import ChatState
from app.llm import judge_model
from app.personas.registry import load_prompt

# strategy labels from the ESConv dataset (Liu et al., 2021)
Strategy = Literal[
  "question",
  "restatement",
  "reflection",
  "self_disclosure",
  "affirmation",
  "suggestion",
  "information",
  "other",
]

class Understanding(BaseModel):
  emotion: str= Field(description="main emotion, one or two words")
  topic: str= Field(description="what it is about, e.g. exams, family, breakup")
  strategy: Strategy
  
def understand(state: ChatState)->dict:
  recent= state["messages"][-8:]
  result= judge_model().with_structured_output(Understanding).invoke(
    [SystemMessage(load_prompt("understand")),*recent]
  )
  return result.model_dump()
