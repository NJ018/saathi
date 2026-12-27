import json
import logging
import re
import unicodedata

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.runtime import Runtime

from app.config import settings
from app.graph.state import ChatState
from app.graph.nodes.respond import reported_usage
from app.llm import guard_model, spend_blocked
from app.personas.registry import load_prompt, render_prompt
from app.graph.context import TurnContext, latest_user_text, previous_user_texts, turn_language
from app.services.turns import CRISIS_METADATA

logger = logging.getLogger(__name__)

# Quick first pass so the obvious cases never depend on an API call.
# The combined assessment/reply call catches indirect signals after this pass.
CRISIS_PATTERNS = re.compile(
  r"\b(suicid\w*|kill myself|end my life|want to die|self[- ]harm|hurt myself|"
  # Indirect wordings. The chat model missed "everyone would be better off without me" in a live run (24 December 2026).
  r"better off (?:dead|without me)|no reason to live|nothing (?:left )?to live for|not worth living|"
  r"(?:don[’']?t|do not) (?:want to|wanna) (?:be alive|exist|live any ?more)|wish i (?:was|were) dead|"
  r"end(?:ing)? it all|take my own life|"
  r"khudkushi|aatmahatya|marna chahta|marna chahti|jeena nahi chahta|jeena nahi chahti|mar jaa?na chaht[ai]|"
  r"jeene (?:ka (?:mann?|mood)|ka koi (?:matlab|fayda)|ki (?:koi )?(?:ichh?a|icchha|wajah|vajah)) nah?in?|"
  r"mere bina sab (?:log )?(?:better|behtar|khush) (?:rahenge|honge|hoga))\b"
  r"|(?:आत्महत्या|खुदकुशी|ख़ुदकुशी|मरना चाहत[ाी]|जीना नहीं चाहत[ाी]|खुद को मार|मर जाना चाहत[ाी]|"
  r"जीने (?:का मन|का कोई मतलब|की (?:कोई )?(?:इच्छा|वजह)) नहीं|(?:खुद|ख़ुद) को (?:खत्म|ख़त्म)|"
  r"मेरे बिना सब (?:लोग )?(?:बेहतर|खुश|ख़ुश) (?:रहेंगे|होंगे|होगा))",
  re.IGNORECASE,
)

def looks_like_crisis(text: str)-> bool:
  # NFC writes ख़ as ख plus a nukta, as the pattern does, whichever way it was typed.
  return bool(CRISIS_PATTERNS.search(unicodedata.normalize("NFC", text)))

def safety_check(state: ChatState)->dict:
  return {"crisis": looks_like_crisis(latest_user_text(state))}

SAFE = re.compile(r"\W*ok\W*", re.I)

def guard(state: ChatState, runtime: Runtime[TurnContext])-> dict:
  """Checks for a crisis when the model gave no usable answer, so nothing has assessed the message.

  It fails safe: a crisis reply nobody needed does far less harm than a stock reply to someone in danger.
  """
  context = runtime.context or TurnContext()
  earlier = previous_user_texts(state, context)[-3:]
  if context.excerpt:
    # Text the user chose to share (a diary excerpt or a mood check-in) is their own, and may be where the worry is.
    earlier = [context.excerpt, *earlier]
  crisis, used = guard_verdict(earlier, latest_user_text(state))
  return {"provider_calls": state.get("provider_calls", 0) + 1,
          **{name: state.get(name, 0) + count for name, count in used.items()}, "crisis": crisis}

def guard_verdict(earlier: list[str], latest: str, model=None, if_unavailable: bool = True)-> tuple[bool, dict]:
  """(whether to treat the message as a crisis, the tokens the safety model reported). One model call,
  to `model` or the usual guard model. Anything but a clear "OK" counts as a crisis; no answer at all
  counts as `if_unavailable`."""
  said = {"earlier": list(earlier), "latest": latest}
  try:
    answer = (model or guard_model()).invoke([SystemMessage(load_prompt("crisis_classifier")),
                                   HumanMessage(json.dumps(said, ensure_ascii=False))])
  except Exception as error:
    logger.warning("Guardrail unavailable (%s)", type(error).__name__)
    spend_blocked(error)
    return if_unavailable, {}
  used = dict(zip(("input_tokens", "output_tokens", "provider_tokens"), reported_usage(answer)))
  return not SAFE.fullmatch(str(answer.content)), used

def screen_shared(state: ChatState, runtime: Runtime[TurnContext])-> dict:
  """Asks the safety model about text the user chose to share (a diary excerpt or a mood check-in), with
  their message, before the companion answers. The chat model missed a hinted crisis in a shared note
  (Mood Insights live run, 24 December 2026), and a hint needs no listed words.

  An answer other than a clear "OK" gets the crisis reply. If the safety model can't be reached, the turn
  goes on and the chat model judges the message, as in any chat, rather than every shared note getting the
  crisis reply during an outage."""
  context = runtime.context or TurnContext()
  shared = f"{context.excerpt}\n\n{latest_user_text(state)}"
  crisis, used = guard_verdict(previous_user_texts(state, context)[-3:], shared, if_unavailable=False)
  return {"provider_calls": state.get("provider_calls", 0) + 1,
          **{name: state.get(name, 0) + count for name, count in used.items()}, "crisis": crisis}

def crisis_reply(state: ChatState, runtime: Runtime[TurnContext])-> dict:
  # Fixed text on purpose. No persona, no LLM, no voice note.
  context = runtime.context or TurnContext()
  text= crisis_text(turn_language(state, context))
  # Tagged so a retried request can recover the reply with its crisis styling.
  return {"messages":[AIMessage(text, response_metadata={CRISIS_METADATA: True})],"draft":"",
          "memory_candidates":[], "crisis":True, "send_as_voice":False}

def crisis_text(language: str)-> str:
  """The fixed crisis reply in one of the reply languages."""
  name = "crisis_reply" if language == "english" else f"crisis_reply_{language}"
  return render_prompt(name,helpline=settings.helpline)
