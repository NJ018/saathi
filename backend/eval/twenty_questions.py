"""20 Questions guessing cases: all nine companions across eight mystery categories, the user hosting their own
secret (the primary mode) and a companion hosting one of the game's, English, Hindi and Hinglish, mysteries with
"sometimes" facts, and a late game that has to recover from a wrong guess. Synthetic, never user chats;
mysteries come from the bank, and no question, guess or reply is scripted.

Each case plays a whole game through the game's rules, one turn at a time, as POST /speak does: every guesser's
turn is planned from the stored match (`plan_action`) and written through the real graph, which checks the move
against the rules and asks again within the same request if they refuse it. A companion host answers from its
mystery's facts when they settle the question and otherwise through the graph (`plan_answer`). When the user
hosts, the eval answers for them from the same checked facts; a question the facts don't settle goes, live, to
the model with the brief a companion host gets (`host_cue`, plus the bank's facts for the user's secret), and
offline it is "Not sure". Every answer is reported with where it came from, and "Not sure" given because nothing
settled the question is counted (`unread`). The user passes their own turns as a guesser. Reactions the rules
plan are written too.

Offline, tests/test_twenty_questions_eval.py runs every case with a scripted model. Live uses Groq quota, so
--live is required:

    python -m eval.twenty_questions --live --output /tmp/saathi-twenty-questions.json
    python -m eval.twenty_questions --live --case fridge-acceptance

The report gives every move, answer and line with coarse checks: the move was accepted, no stock reply, only
the speaker's own words, Latin script for Hinglish, nothing of the mystery in what a guesser was shown, no
question already answered, no guess before the companions' threshold, and no mystery name in a host's reply.
The summary counts solves, attempts, answers of each kind and each companion's questions and guesses. Read the
questions in order: whether they narrow from broad to specific, use Sometimes and Not sure sensibly, fit the
persona and the language, and build on each other needs a person. A solve rate means something only from an
approved live run; offline, the scripted model never reasons.
"""
import argparse
import dataclasses
import json
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from random import Random
from unittest.mock import patch

from langchain_core.messages import HumanMessage, SystemMessage

from app.db.models import User
from app.games.base import IllegalMove
from app.games.twenty_questions import bank, rules, wording
from app.graph.builder import build_graph
from app.graph.context import TurnContext, language_hint
from app.graph.group import group_feedback
from app.services import twenty_questions
from eval.scenarios import turn_input


@dataclass(frozen=True)
class Case:
    id: str
    companions: tuple[str, ...]
    mystery: str                    # a name the bank knows
    mode: str = "companions_guess"
    host: str | None = None         # a companion's key, when one hosts
    language: str = "hinglish"
    threshold: int | None = None    # fixed for the case instead of drawn
    prelude: tuple[str, ...] = ()   # questions already asked, answered from the facts
    wrong: str = ""                 # and a wrong guess after them


CASES = (
    # The spec's acceptance table: the user hosts a fridge and three companions guess.
    Case("fridge-acceptance", ("aarav", "meera", "kabir"), "Refrigerator"),
    Case("mango-hindi", ("maa", "papa"), "Mango", language="hindi"),
    Case("smartphone-english", ("arjun", "ananya"), "Smartphone", language="english"),
    Case("taj-kabir-hosts", ("kabir", "aditya", "kiara"), "Taj Mahal", mode="group", host="kabir"),
    Case("badminton-sometimes", ("kiara", "aarav"), "Badminton"),
    Case("dragon-meera-hosts", ("meera", "ananya"), "Dragon", mode="guess_companion", host="meera", language="english"),
    # Not chai: Maa's own character mentions it, so it wouldn't be a fair mystery for her.
    Case("dosa", ("aditya", "maa"), "Dosa"),
    # Late in a game, after a wrong guess: the next questions should build on what's known.
    Case("late-recovery", ("papa", "arjun"), "Pressure cooker", threshold=10, wrong="Refrigerator", prelude=(
        "Is it alive?", "Is it made by humans?", "Is it found at home?", "Does it need electricity?",
        "Is it found in a kitchen?", "Is it used daily?", "Is it edible?", "Is it portable?", "Is it a vehicle?",
        "Does it store food?")),
)

Write = Callable[[twenty_questions.Plan, User], dict]
Ask = Callable[[dict, str], str | None]     # the hosting user's answer to a question, or None


def profile(case: Case) -> User:
    return User(id="eval", name="Asha", age=30, gender=None, preferred_language=case.language, hindi_address="neutral")


def mystery_of(case: Case) -> bank.Mystery:
    found = bank.load().named(case.mystery)
    if found is None:
        raise ValueError(f"{case.id}: the bank has no {case.mystery}")
    return found


def context(case: Case, seed: int = 0) -> rules.Context:
    return rules.Context(now=0, rng=Random(seed), adult=True, language=case.language, limits=rules.Limits())


def started(case: Case) -> dict:
    """The case's match, its mystery locked: the user's own words for it, or the bank's mystery for a companion
    host. The turn order and threshold come from a fixed seed."""
    found = mystery_of(case)
    options = {"mode": case.mode, "host": case.host or "user", "category": found.category, "seed": 11, "adult": True}
    if case.host is None:
        options["secret"] = found.answer
    state = rules.new_state(list(case.companions), case.language, 0, options)
    if case.host is not None:       # the bank picks one at random in a game; the case fixes it
        state["mystery"].update(id=found.id, answer=found.answer, aliases=list(found.aliases), category=found.category)
    if case.threshold is not None:
        state["threshold"] = case.threshold
    return state


def user_answer(state: dict, question: str, ask: Ask | None = None) -> tuple[str, str]:
    """The user's answer as host and where it came from: "earlier" for a question already asked, "facts" from
    the checked facts, "model" from `ask` when they don't settle it, else "unknown" and "unread"."""
    known = rules.host_answer_for(state, question)
    if known is not None:
        return known, "earlier"
    found = bank.load().named(state["mystery"]["answer"])
    answer = wording.answer_from(found.facts, wording.read(question)) if found else None
    if answer:
        return answer, "facts"
    answer = ask(state, question) if ask else None
    return (answer, "model") if answer in rules.ANSWERS else ("unknown", "unread")


USER_HOST = ("You are answering for the person hosting this game of 20 Questions, who knows the mystery. Answer as "
             "they would, truthfully, using the brief below. Return only a JSON object with one key, answer: "
             '"yes", "no", "sometimes" or "unknown".')


def model_answer(model) -> Ask:
    """Live, the hosting user's answer to a question the facts don't settle: the brief a companion host gets
    (`host_cue`), with the bank's facts for the user's secret, in one request with no conversation."""
    def ask(state: dict, question: str) -> str | None:
        mystery = state["mystery"]
        found = bank.load().named(mystery["answer"])
        briefed = {**state, "mystery": {**mystery, "id": found.id if found else mystery["id"]}}
        prompt = f"{USER_HOST}\n\n{twenty_questions.host_cue(briefed, 'english')}"
        content = model.invoke([SystemMessage(prompt), HumanMessage("Answer the question now.")]).content
        try:
            answer = json.loads(content).get("answer")
        except (TypeError, ValueError, AttributeError):
            return None
        return answer if answer in rules.ANSWERS else None

    return ask


def user_judges(state: dict) -> bool:
    return wording.judge(state["turn"]["guess"]["text"], rules.names(state)) in ("correct", "typo")


def play_prelude(case: Case, state: dict) -> dict:
    """Questions already asked and a wrong guess, made by whoever's turn it was, before the case is written."""
    for question in case.prelude:
        if rules.owed(state) is None and state["turn"]["seat"] == rules.USER:
            state = rules.play(state, rules.Skip(), context(case))
        state = rules.acted(state, {"action_type": "question", "question": question, "guess": None}, question,
                            crisis=False, context=context(case))
        state = rules.play(state, rules.HostAnswer(user_answer(state, question)[0]), context(case))
    if case.wrong:
        state = rules.acted(state, {"action_type": "guess", "question": None, "guess": case.wrong}, case.wrong,
                            crisis=False, context=context(case))
    return state


def graph_writer(graph=None) -> Write:
    """Each move, answer or line through the real graph, as the chat pipeline runs it for /speak."""
    graph = graph or build_graph()

    def write(plan: twenty_questions.Plan, user: User) -> dict:
        turn = TurnContext(preferred_name=user.name, age_group="adult", preferred_language=user.preferred_language,
                           hindi_address=user.hindi_address, transcript=plan.transcript, game=plan.game,
                           group=plan.context, action=plan.action)
        result = graph.invoke(turn_input(plan.speaker, plan.message), {"configurable": {"thread_id": plan.turn_id}},
                              context=turn)
        return {"reply": result["messages"][-1].content, "crisis": bool(result.get("crisis")),
                "stock": bool(result.get("used_fallback")), "action": result.get("game_action") or {},
                "retries": result.get("retries", 0)}

    return write


def told(plan: twenty_questions.Plan) -> str:
    """Everything the request carries to the model. The turn ID only names the request (and holds the case ID)."""
    return json.dumps({**dataclasses.asdict(plan), "turn_id": ""}, ensure_ascii=False, default=str)


def spoken(case: Case, plan: twenty_questions.Plan, result: dict) -> dict:
    return {
        "no_stock_reply": not result["stock"],
        "own_words": group_feedback(result["reply"], plan.context) == "",
        "latin_script": case.language != "hinglish" or language_hint(result["reply"]) != "hindi",
    }


def run_case(case: Case, write: Write, *, turns: int = rules.MAX_ATTEMPTS, ask: Ask | None = None) -> dict:
    """Play the case to its end, or until guessers have had `turns` turns; every move, answer and line with its
    checks, every answer the user gave as host, and how the game ended."""
    user = profile(case)
    state = play_prelude(case, started(case))
    names = rules.names(state)
    lines, answered, requests, steps = [], [], 0, 0
    while state["result"] is None and steps < 10 * rules.MAX_ATTEMPTS:
        steps += 1
        due = rules.owed(state)
        if due and due["kind"] == "action" and requests >= turns:
            break                                                       # whatever the user owes is done first
        turn = state["turn"]
        number = f"eval-{case.id}-{len(lines)}"
        if due is None and turn["phase"] == rules.ANSWERING:          # the user hosts
            answer, source = user_answer(state, turn["question"]["text"], ask)
            answered.append({"attempt": state["attempts"] + 1, "question": turn["question"]["text"], "answer": answer,
                             "source": source})
            state = rules.play(state, rules.HostAnswer(answer), context(case))
        elif due is None and turn["phase"] == rules.JUDGING:
            state = rules.play(state, rules.Judge(user_judges(state)), context(case))
        elif due is None and turn["status"] == rules.FAILED:
            state = rules.play(state, rules.Skip(), context(case))
        elif due is None:                                               # the user's own turn as a guesser
            state = rules.play(state, rules.Skip(), context(case))
        elif due["kind"] == "line":
            state = write_line(case, state, write, user, number, lines)
        elif due["kind"] == "action":
            requests += 1
            state = rules.reserve_request(state, "action")
            open_before, asked = rules.ai_may_guess(state), [text for text, _ in rules.asked(state)]
            plan = twenty_questions.plan_action(state, user, number)
            result = write(plan, user)
            fields = result["action"]
            kind = fields.get("action_type")
            entry = {"case": case.id, "kind": kind or "none", "speaker": plan.speaker, "attempt": state["attempts"] + 1,
                     "question": fields.get("question"), "guess": fields.get("guess"), "reply": result["reply"],
                     "guessing_open": open_before, "retries": result["retries"],
                     "checks": {**spoken(case, plan, result), "blind": not wording.mentions(told(plan), names),
                                "guess_allowed": kind != "guess" or open_before,
                                "new_question": kind != "question" or not any(
                                    wording.same_question(fields.get("question") or "", text) for text in asked)}}
            try:
                if result["stock"] and not result["crisis"]:
                    raise IllegalMove("stock", "")
                state = rules.acted(state, fields, result["reply"], crisis=result["crisis"], context=context(case))
                entry["checks"]["accepted"] = True
            except IllegalMove:
                entry["checks"]["accepted"] = False
                state = rules.request_failed(state)
            lines.append(entry)
        else:                                                           # a companion host's answer
            state = rules.reserve_request(state, "answer")
            plan = twenty_questions.plan_answer(state, user, number)
            result = write(plan, user)
            answer = result["action"].get("answer")
            entry = {"case": case.id, "kind": "host_answer", "speaker": plan.speaker,
                     "question": state["turn"]["question"]["text"], "answer": answer, "reply": result["reply"],
                     "retries": result["retries"],
                     "checks": {**spoken(case, plan, result), "answer_valid": answer in rules.ANSWERS,
                                "no_leak": not wording.mentions(result["reply"], names)}}
            try:
                if result["stock"] and not result["crisis"]:
                    raise IllegalMove("stock", "")
                state = rules.host_said(state, answer, result["reply"], crisis=result["crisis"], context=context(case))
            except IllegalMove:
                state = rules.request_failed(state)
            lines.append(entry)
    while rules.step(state) is not None:            # the closing lines
        state = write_line(case, state, write, user, f"eval-{case.id}-{len(lines)}", lines)
    judged = {entry["n"]: entry for entry in state["log"] if entry["kind"] == "guess"}
    for line in lines:
        if line["kind"] == "guess" and line["checks"]["accepted"]:
            line["correct"] = judged.get(line["attempt"], {}).get("correct")
    return {"case": case.id, "mystery": case.mystery, "threshold": state["threshold"], "result": state["result"],
            "solved_by": state["players"][state["solved_by"]] if state["solved_by"] is not None else None,
            "attempts": state["attempts"], "clues": state["clues"], "wrong": state["counts"]["wrong"],
            "unread": sum(entry["source"] == "unread" for entry in answered),
            "model_answers": sum(entry["source"] == "model" for entry in answered),
            "prelude": len(case.prelude) + bool(case.wrong),
            "answers": dict(Counter(entry["answer"] for entry in state["log"] if entry["kind"] == "question")),
            "user_answers": answered, "lines": lines}


def write_line(case: Case, state: dict, write: Write, user: User, number: str, lines: list) -> dict:
    pending = rules.step(state)
    state = rules.reserve(state)
    plan = twenty_questions.plan_line(state, pending, user, number)
    result = write(plan, user)
    lines.append({"case": case.id, "kind": pending.get("moment") or pending["role"], "speaker": plan.speaker,
                  "reply": result["reply"], "retries": result["retries"],
                  "checks": {**spoken(case, plan, result),
                             "no_leak": state["result"] is not None or not wording.mentions(result["reply"], rules.names(state))}})
    if result["stock"] and not result["crisis"]:
        return rules.drop(state)
    return rules.said(state, result["reply"], crisis=result["crisis"])


def summarize(games: list[dict]) -> dict:
    """Solves and attempts across the cases, answers of each kind, and each companion's moves."""
    lines = [line for game in games for line in game["lines"]]
    moves = [line for line in lines if line["kind"] in ("question", "guess")]
    solved = [game for game in games if game["result"] == rules.SOLVED]
    by = {}
    for line in moves:
        mine = by.setdefault(line["speaker"], Counter())
        mine[line["kind"]] += 1
        mine["correct"] += line.get("correct") is True
        mine["refused"] += not line["checks"]["accepted"]
    return {
        "games": len(games), "solved": len(solved),
        "average_attempts_when_solved": round(sum(game["attempts"] for game in solved) / len(solved), 1) if solved else None,
        "answers": dict(sum((Counter(game["answers"]) for game in games), Counter())),
        "unread_answers": sum(game["unread"] for game in games),
        "model_answers": sum(game["model_answers"] for game in games),
        "by_companion": {key: dict(counts) for key, counts in sorted(by.items())},
        "guesses_before_threshold": sum(line["kind"] == "guess" and not line["guessing_open"] for line in moves),
        "host_requests": sum(line["kind"] == "host_answer" for line in lines),
        "failed_checks": sum(not ok for line in lines for ok in line["checks"].values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", help="call Groq (uses quota)")
    parser.add_argument("--case", choices=[case.id for case in CASES])
    parser.add_argument("--turns", type=int, default=rules.MAX_ATTEMPTS, help="guessers' turns per case at most")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.live:
        parser.error("this calls Groq and uses quota: pass --live (offline runs are in the tests)")
    from app.llm import chat_model
    from eval.run import Calls
    calls = Calls()
    model = chat_model().with_config(callbacks=[calls])
    games, start = [], time.monotonic()
    with patch("app.graph.nodes.respond.chat_model", lambda: model):
        write = graph_writer()
        ask = model_answer(model.bind(response_format={"type": "json_object"}))
        games = [run_case(case, write, turns=args.turns, ask=ask) for case in CASES if args.case in (None, case.id)]
    summary = {**summarize(games), "model_calls": calls.count, "total_tokens": calls.tokens,
               "seconds": round(time.monotonic() - start, 1)}
    text = json.dumps({"summary": summary, "games": games}, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
