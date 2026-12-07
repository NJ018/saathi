import logging
from typing import Literal

from groq import BadRequestError
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import SystemMessage
from pydantic import BaseModel, Field, ValidationError

from app.graph.state import ChatState
from app.llm import judge_model
from app.personas.registry import load_prompt

logger = logging.getLogger(__name__)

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
  try:
    result= judge_model().with_structured_output(
      Understanding, method="json_schema", strict=True
    ).invoke(
      [SystemMessage(load_prompt("understand")),*recent]
    )
  except BadRequestError as error:
    body = error.body if isinstance(error.body, dict) else {}
    detail = body.get("error", body)
    code = detail.get("code") if isinstance(detail, dict) else None
    if code not in {"tool_use_failed", "json_validate_failed"}:
      raise
    logger.warning("Understanding output rejected; using neutral context (code=%s)", code)
    return {"emotion": "unclear", "topic": "unclear", "strategy": "question"}
  except (OutputParserException, ValidationError):
    logger.warning("Understanding output could not be parsed; using neutral context")
    return {"emotion": "unclear", "topic": "unclear", "strategy": "question"}
  return result.model_dump()
