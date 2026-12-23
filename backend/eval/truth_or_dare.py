"""Truth or Dare interaction cases: the spec's Aarav–Kiara, Aarav–Ananya and Papa–Maa scenarios, a
companion's challenge to another, and a callback to a nickname from an earlier turn. Synthetic, never
user chats.

Each case plays real moves through the game's rules, then has every planned line written through the
real graph the way POST /speak does it (`plan_for`, the temporary graph, no saved details), one line at a
time, so each companion reads the actual lines before its own.

Offline, tests/test_truth_or_dare_eval.py runs every case with a scripted model. Live uses Groq quota,
so --live is required:

    python -m eval.truth_or_dare --live --output /tmp/saathi-truth-or-dare.json
    python -m eval.truth_or_dare --live --case papa-maa

The report gives each line with coarse checks: the planned speaker, only their own words (the group
checker's verdict), Latin script for Hinglish, no stock reply, no line repeated, and the earlier line
seen. Read every reply: naturalness, persona, humour and relationship boundaries need a person.
"""
import argparse
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from random import Random
from unittest.mock import patch

from app.db.models import User
from app.games.truth_or_dare import rules
from app.graph.builder import build_graph
from app.graph.context import TurnContext, language_hint
from app.graph.group import group_feedback
from app.personas.registry import CHARACTERS
from app.services import truth_or_dare
from eval.scenarios import turn_input

PROFILE = User(id="eval", name="Asha", age=30, gender=None, preferred_language="hinglish", hindi_address="neutral")


@dataclass(frozen=True)
class Turn:
    active: int                     # whose turn: 1-3 for the companions, in the case's order
    kind: str
    challenge: str = ""             # the user's own truth or dare for the companion
    delegate: str | None = None     # or the companion who writes it instead
    said: tuple[str, ...] = ()      # fixed lines for a setup turn; the turn under test leaves it empty


@dataclass(frozen=True)
class Case:
    id: str
    companions: tuple[str, ...]
    turns: tuple[Turn, ...]
    speakers: tuple[str, ...]       # who should speak in the last turn, in order
    remembers: str = ""             # earlier words the first speaker must be shown


CASES = (
    Case("aarav-kiara", ("aarav", "kiara"), (Turn(1, "truth", "Aarav, do you think Kiara likes me?"),),
         ("aarav", "kiara")),
    Case("aarav-ananya", ("aarav", "ananya"), (Turn(1, "truth", "Aarav, do you like Ananya Didi?"),),
         ("aarav", "ananya")),
    Case("papa-maa", ("papa", "maa"), (Turn(1, "dare", "Papa, Maa ko bolo ki woh buddhi ho rahi hain"),),
         ("papa", "maa", "papa")),
    Case("aarav-dares-kabir", ("aarav", "kabir"), (Turn(2, "dare", delegate="aarav"),), ("aarav", "kabir", "aarav")),
    Case("nickname-callback", ("papa", "maa", "aarav"), (
        Turn(2, "dare", "Maa, Papa ko ek naya nickname do", said=(
            "Aaj se aapka naam Chai Commissioner hai, ji. Har cup ka hisaab aap hi rakhte ho.",
            "Chai Commissioner? Theek hai, par commission mein ek extra cup milega.",
            "Extra cup? Pehle pichhle teen ka hisaab do, Commissioner ji.",
        )),
        Turn(3, "truth", "Aarav, Papa ka naya naam kya hai, aur kya woh suit karta hai?"),
    ), ("aarav", "papa"), remembers="Chai Commissioner"),
)

Write = Callable[[truth_or_dare.Plan], dict]


def context(**values) -> rules.Context:
    return rules.Context(now=0, rng=Random(5), adult=True, **values)


def graph_writer(graph=None) -> Write:
    """Each line through the real graph, as the chat pipeline runs it for /speak."""
    graph = graph or build_graph()

    def write(plan: truth_or_dare.Plan) -> dict:
        turn = TurnContext(preferred_name=PROFILE.name, age_group="adult", preferred_language=PROFILE.preferred_language,
                           hindi_address=PROFILE.hindi_address, transcript=plan.transcript, game=plan.game,
                           group=plan.context)
        result = graph.invoke(turn_input(plan.speaker, plan.message), {"configurable": {"thread_id": plan.turn_id}},
                              context=turn)
        return {"reply": result["messages"][-1].content, "crisis": bool(result.get("crisis")),
                "stock": bool(result.get("used_fallback")), "retries": result.get("retries", 0)}

    return write


def seen(plan: truth_or_dare.Plan, text: str) -> bool:
    return any(item["text"] == text for item in (*plan.transcript, *plan.context.said_since)) or text == plan.message


def run_case(case: Case, write: Write) -> list[dict]:
    """Play the case; the lines of its last turn, each with its checks."""
    state = rules.new_state(list(case.companions), "hinglish", 0)
    report: list[dict] = []
    for turn in case.turns:
        state["cycle"] = [turn.active]
        state = rules.play(state, rules.Spin(), context())
        state["turn"]["kind"] = turn.kind        # a companion's own pick is random; the case fixes it
        if turn.delegate:
            state = rules.play(state, rules.Delegate(turn.delegate), context())
        else:
            named = truth_or_dare.named_in(turn.challenge, state)
            state = rules.play(state, rules.Challenge(turn.challenge), context(named=named))
        fixed, previous = list(turn.said), None
        while (pending := rules.step(state)) is not None:
            state = rules.reserve(state)
            if fixed:
                text = fixed.pop(0)
            else:
                plan = truth_or_dare.plan_for(state, pending, PROFILE, f"eval-{case.id}-{len(report)}")
                result = write(plan)
                text = result["reply"]
                earlier, first = [line["reply"] for line in report], not report
                report.append({
                    "case": case.id, "speaker": plan.speaker, "role": pending["role"], "reply": text,
                    "expected": case.speakers[len(report)] if len(report) < len(case.speakers) else None,
                    "checks": {
                        "own_words": group_feedback(text, plan.context) == "",
                        "latin_script": language_hint(text) != "hindi",
                        "no_stock_reply": not result["stock"],
                        "not_repeated": text not in earlier,
                        "saw_previous_line": previous is None or seen(plan, previous),
                        "remembers": not (case.remembers and first)
                        or case.remembers in json.dumps(plan.transcript, ensure_ascii=False),
                    },
                    "retries": result.get("retries", 0),
                })
            previous = text
            state = rules.said(state, text, named=truth_or_dare.named_in(text, state))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", help="call Groq (uses quota)")
    parser.add_argument("--case", choices=[case.id for case in CASES])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.live:
        parser.error("this calls Groq and uses quota: pass --live (offline runs are in the tests)")
    from app.core.egress import require_online
    require_online("a live evaluation")
    from app.llm import chat_model
    from eval.run import Calls
    calls = Calls()
    model = chat_model().with_config(callbacks=[calls])
    lines, start = [], time.monotonic()
    with patch("app.graph.nodes.respond.chat_model", lambda: model):
        write = graph_writer()
        for case in CASES:
            if args.case in (None, case.id):
                lines += run_case(case, write)
    summary = {"lines": len(lines), "model_calls": calls.count, "total_tokens": calls.tokens,
               "seconds": round(time.monotonic() - start, 1),
               "failed_checks": sum(not ok for line in lines for ok in line["checks"].values()),
               "wrong_speaker": sum(line["speaker"] != line["expected"] for line in lines)}
    text = json.dumps({"summary": summary, "lines": lines}, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
