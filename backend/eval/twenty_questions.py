"""20 Questions cases: all nine companions, one per game, across nine categories, English, Hindi and Hinglish,
secrets with "sometimes" facts, and a late game that has to recover from a wrong guess. Synthetic, never user
chats; both secrets come from the bank, and none of the companion's questions, guesses or replies is scripted.

Each case plays a whole two-player game through the game's rules, one turn at a time, as POST /speak does. The
user's turns ask the case language's fixed questions about the companion's secret; the companion answers from
its secret's facts when they settle a question and otherwise through the graph (`plan_answer`). The
companion's turns are planned from the stored match (`plan_action`) and written through the real graph, which
checks the move against the rules and asks again within the same request if they refuse it. The eval answers
the companion's questions for the user from the user's secret's checked facts; a question they don't settle
goes, live, to the model with the brief the companion gets for its own answers (`host_cue`, turned round to
the user's secret), and offline it is "Not sure". Every answer is reported with where it came from, and "Not
sure" given because nothing settled the question is counted (`unread`). The user never guesses, so a case
ends when the companion guesses the user's secret or both players' attempts are used. Its closing line is
written too.

Offline, tests/test_twenty_questions_eval.py runs every case with a scripted model. Live uses Groq quota, so
--live is required:

    python -m eval.twenty_questions --live --output /tmp/saathi-twenty-questions.json
    python -m eval.twenty_questions --live --case fridge-acceptance

The report gives every move, answer and line with coarse checks: the move was accepted, no stock reply, only
the speaker's own words, Latin script for Hinglish, neither secret in what the companion was shown on its turn,
no question already answered, no guess before its threshold, and its own secret never in an answer it wrote.
The summary counts how games ended, attempts, answers of each kind and each companion's questions and guesses.
Read the questions in order: whether they narrow from broad to specific, use Sometimes and Not sure sensibly,
fit the persona and the language, and build on each other needs a person. A solve rate means something only
from an approved live run; offline, the scripted model never reasons.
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
from app.games.twenty_questions import bank, lines, rules, wording
from app.graph.builder import build_graph
from app.graph.context import TurnContext, language_hint
from app.graph.group import group_feedback
from app.services import twenty_questions
from eval.scenarios import turn_input

USER, COMPANION = rules.USER, rules.COMPANION


@dataclass(frozen=True)
class Case:
    id: str
    companion: str
    secret: str                     # the user's secret: a name the bank knows, so its facts can answer for them
    theirs: str                     # the companion's, fixed for the case where a game draws it
    language: str = "hinglish"
    threshold: int | None = None    # fixed for the case instead of drawn
    prelude: tuple[str, ...] = ()   # the companion's questions already asked, answered from the facts
    wrong: str = ""                 # and a wrong guess of its own after them


CASES = (
    # The specification's example: Arjun against the user's fridge, with an umbrella of his own.
    Case("fridge-acceptance", "arjun", "Refrigerator", "Umbrella"),
    Case("mango-hindi", "maa", "Mango", "Banana", language="hindi"),
    Case("smartphone-english", "ananya", "Smartphone", "Laptop", language="english"),
    Case("taj-mahal", "kabir", "Taj Mahal", "India Gate"),
    Case("badminton-sometimes", "kiara", "Badminton", "Cricket"),
    Case("dragon-english", "meera", "Dragon", "Unicorn", language="english"),
    Case("dosa", "aditya", "Dosa", "Samosa"),
    Case("elephant", "aarav", "Elephant", "Peacock"),
    # Late in a game, after a wrong guess: the next questions should build on what's known.
    Case("late-recovery", "papa", "Pressure cooker", "Ceiling fan", threshold=10, wrong="Refrigerator", prelude=(
        "Is it alive?", "Is it made by humans?", "Is it found at home?", "Does it need electricity?",
        "Is it found in a kitchen?", "Is it used daily?", "Is it edible?", "Is it portable?", "Is it a vehicle?",
        "Does it store food?")),
)

# The user's own questions about the companion's secret, in the case's language, one a turn. Some are read from
# the facts and some need the companion's answer request.
USER_QUESTIONS = {
    "english": ("Is it alive?", "Is it made by people?", "Is it found at home?", "Does it need electricity?",
                "Can you eat it?", "Is it bigger than a shoebox?", "Would a child enjoy it?", "Is it used every day?",
                "Can you carry it easily?", "Is it found outdoors?", "Is it older than a hundred years?",
                "Does it make a sound?", "Is it expensive?", "Is it famous in India?", "Is it soft?", "Is it colourful?",
                "Is it used for fun?", "Would you give it as a gift?", "Is it heavy?", "Does it move?"),
    "hinglish": ("Kya ye zinda hai?", "Kya ise insaan banate hain?", "Kya ye ghar mein milti hai?",
                 "Kya ise bijli chahiye?", "Kya ise kha sakte hain?", "Kya ye joote ke dabbe se badi hai?",
                 "Kya bachchon ko ye pasand aati hai?", "Kya iska roz use hota hai?", "Kya ise aasani se utha sakte hain?",
                 "Kya ye bahar milti hai?", "Kya ye sau saal se purani hai?", "Kya isse awaaz aati hai?",
                 "Kya ye mehngi hai?", "Kya ye India mein famous hai?", "Kya ye naram hai?", "Kya ye rangeen hai?",
                 "Kya ye masti ke liye hai?", "Kya ise gift mein de sakte hain?", "Kya ye bhaari hai?",
                 "Kya ye apne aap chalti hai?"),
    "hindi": ("क्या यह ज़िंदा है?", "क्या इसे इंसान बनाते हैं?", "क्या यह घर में मिलती है?", "क्या इसे बिजली चाहिए?",
              "क्या इसे खा सकते हैं?", "क्या यह जूते के डिब्बे से बड़ी है?", "क्या बच्चों को यह पसंद है?",
              "क्या इसका रोज़ इस्तेमाल होता है?", "क्या इसे आसानी से उठा सकते हैं?", "क्या यह बाहर मिलती है?",
              "क्या यह सौ साल से पुरानी है?", "क्या इससे आवाज़ आती है?", "क्या यह महंगी है?", "क्या यह भारत में मशहूर है?",
              "क्या यह नरम है?", "क्या यह रंगीन है?", "क्या यह मज़े के लिए है?", "क्या इसे तोहफ़े में दे सकते हैं?",
              "क्या यह भारी है?", "क्या यह अपने आप चलती है?"),
}

Write = Callable[[twenty_questions.Plan, User], dict]
Ask = Callable[[dict, str], str | None]     # the user's answer to the companion's question, or None


def profile(case: Case) -> User:
    return User(id="eval", name="Asha", age=30, gender=None, preferred_language=case.language, hindi_address="neutral")


def mystery_of(name: str) -> bank.Mystery:
    found = bank.load().named(name)
    if found is None:
        raise ValueError(f"the bank has no {name}")
    return found


def context(case: Case, seed: int = 0) -> rules.Context:
    return rules.Context(now=0, rng=Random(seed), adult=True, language=case.language, limits=rules.Limits())


def user_turn(case: Case, state: dict) -> dict:
    """The user's turn: the next of the case's questions they haven't asked. A question the companion's facts
    don't settle waits for its answer request."""
    asked = {text for text, _ in rules.asked(state, USER)}
    question = next(text for text in USER_QUESTIONS[case.language] if text not in asked)
    return rules.play(state, rules.Question(question), context(case))


def started(case: Case) -> dict:
    """The case's match with both secrets locked: the user's own words for theirs, and the companion's fixed
    where a game draws it. The threshold comes from a fixed seed unless the case sets it."""
    mine, theirs = mystery_of(case.secret), mystery_of(case.theirs)
    assert mine.category == theirs.category, case.id
    state = rules.new_state([case.companion], case.language, 0, {"category": mine.category, "secret": mine.answer,
                                                                  "seed": 11, "adult": True})
    state["mysteries"][COMPANION] = rules.bank_record(theirs)
    if case.threshold is not None:
        state["threshold"] = case.threshold
    return play_prelude(case, state)


def user_answer(state: dict, question: str, ask: Ask | None = None) -> tuple[str, str]:
    """The user's answer about their secret and where it came from: "earlier" for a question already asked,
    "facts" from the checked facts, "model" from `ask` when they don't settle it, else "unknown" and "unread"."""
    for earlier, answer in rules.asked(state, COMPANION):
        if wording.same_question(question, earlier):
            return answer, "earlier"
    found = bank.load().named(state["mysteries"][USER]["answer"])
    answer = wording.answer_from(found.facts, wording.read(question)) if found else None
    if answer:
        return answer, "facts"
    answer = ask(state, question) if ask else None
    return (answer, "model") if answer in rules.ANSWERS else ("unknown", "unread")


USER_HOST = ("You are answering for the user in this game of 20 Questions: the companion asked about the user's secret. "
             "The brief below is written for a player answering about their own secret; answer as that player would, "
             'truthfully. Return only a JSON object with one key, answer: "yes", "no", "sometimes" or "unknown".')


def turned_round(state: dict) -> dict:
    """The match as if the user were the companion, so `host_cue` briefs on the user's secret, its facts and the
    companion's earlier questions."""
    mine = state["mysteries"][USER]
    found = bank.load().named(mine["answer"])
    return {**state, "mysteries": [state["mysteries"][COMPANION], {**mine, "id": found.id if found else None}],
            "log": [{**entry, "seat": rules.other(entry["seat"])} for entry in state["log"]]}


def model_answer(model) -> Ask:
    """Live, the user's answer to a question the facts don't settle: the companion's own answer brief
    (`host_cue`), turned round to the user's secret, in one request with no conversation."""
    def ask(state: dict, question: str) -> str | None:
        prompt = f"{USER_HOST}\n\n{twenty_questions.host_cue(turned_round(state), 'english')}"
        content = model.invoke([SystemMessage(prompt), HumanMessage("Answer the question now.")]).content
        try:
            answer = json.loads(content).get("answer")
        except (TypeError, ValueError, AttributeError):
            return None
        return answer if answer in rules.ANSWERS else None

    return ask


def user_judges(state: dict) -> bool:
    return wording.judge(state["turn"]["guess"]["text"], rules.names(state, USER)) in ("correct", "typo")


def play_prelude(case: Case, state: dict) -> dict:
    """The companion's questions already asked and its wrong guess, with the user's turns between them, before
    the case is written. An answer the facts don't give is Not sure."""
    def answered(state: dict) -> dict:
        if (rules.owed(state) or {}).get("kind") == "answer":       # the facts didn't settle the user's question
            return rules.host_said(state, "unknown", lines.line("unknown", case.language, 0), crisis=False,
                                   context=context(case))
        return state

    for question in case.prelude:
        state = answered(user_turn(case, state))
        state = rules.acted(state, {"action_type": "question", "question": question, "guess": None}, question,
                            crisis=False, context=context(case))
        state = rules.play(state, rules.HostAnswer(user_answer(state, question)[0]), context(case))
    if case.wrong:
        state = answered(user_turn(case, state))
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
    """Play the case to its end, or until the companion has had `turns` turns; every move, answer and line with
    its checks, every answer the user gave, and how the game ended."""
    user = profile(case)
    state = started(case)
    mine, own = rules.names(state, USER), rules.names(state, COMPANION)
    written, answered, requests, steps = [], [], 0, 0
    while state["result"] is None and steps < 20 * rules.MAX_ATTEMPTS:
        steps += 1
        due = rules.owed(state)
        if due and due["kind"] == "action" and requests >= turns:
            break                                                       # whatever the user owes is done first
        turn = state["turn"]
        number = f"eval-{case.id}-{len(written)}"
        if due is None and turn["phase"] == rules.ANSWERING:          # the user answers the companion
            answer, source = user_answer(state, turn["question"]["text"], ask)
            answered.append({"attempt": state["attempts"][COMPANION] + 1, "question": turn["question"]["text"],
                             "answer": answer, "source": source})
            state = rules.play(state, rules.HostAnswer(answer), context(case))
        elif due is None and turn["phase"] == rules.JUDGING:
            state = rules.play(state, rules.Judge(user_judges(state)), context(case))
        elif due is None and turn["status"] == rules.FAILED:
            state = rules.play(state, rules.Skip(), context(case))
        elif due is None:                                               # the user's own turn
            state = user_turn(case, state)
        elif due["kind"] == "line":
            state = write_line(case, state, write, user, number, written)
        elif due["kind"] == "action":
            requests += 1
            state = rules.reserve_request(state, "action")
            open_before, asked = rules.ai_may_guess(state), [text for text, _ in rules.asked(state, COMPANION)]
            plan = twenty_questions.plan_action(state, user, number)
            result = write(plan, user)
            fields = result["action"]
            kind = fields.get("action_type")
            told_now = told(plan)
            entry = {"case": case.id, "kind": kind or "none", "speaker": plan.speaker,
                     "attempt": state["attempts"][COMPANION] + 1, "question": fields.get("question"),
                     "guess": fields.get("guess"), "reply": result["reply"], "guessing_open": open_before,
                     "retries": result["retries"],
                     "checks": {**spoken(case, plan, result), "blind": not wording.mentions(told_now, mine),
                                "blind_to_own": not wording.mentions(told_now, own),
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
            written.append(entry)
        else:                                                           # the companion answers about its secret
            state = rules.reserve_request(state, "answer")
            plan = twenty_questions.plan_answer(state, user, number)
            result = write(plan, user)
            answer = result["action"].get("answer")
            entry = {"case": case.id, "kind": "answer", "speaker": plan.speaker,
                     "question": state["turn"]["question"]["text"], "answer": answer, "reply": result["reply"],
                     "retries": result["retries"],
                     "checks": {**spoken(case, plan, result), "answer_valid": answer in rules.ANSWERS,
                                "no_leak": not wording.mentions(result["reply"], own),
                                "blind": not wording.mentions(told(plan), mine)}}
            try:
                if result["stock"] and not result["crisis"]:
                    raise IllegalMove("stock", "")
                state = rules.host_said(state, answer, result["reply"], crisis=result["crisis"], context=context(case))
            except IllegalMove:
                state = rules.request_failed(state)
            written.append(entry)
    while rules.step(state) is not None:            # the closing line
        state = write_line(case, state, write, user, f"eval-{case.id}-{len(written)}", written)
    judged = {entry["n"]: entry for entry in state["log"] if entry["kind"] == "guess" and entry["seat"] == COMPANION}
    for line in written:
        if line["kind"] == "guess" and line["checks"]["accepted"]:
            line["correct"] = judged.get(line["attempt"], {}).get("correct")
    return {"case": case.id, "companion": case.companion, "secret": case.secret, "theirs": case.theirs,
            "threshold": state["threshold"], "result": state["result"], "attempts": list(state["attempts"]),
            "clues": list(state["clues"]), "wrong": rules.wrong_counts(state),
            "unread": sum(entry["source"] == "unread" for entry in answered),
            "model_answers": sum(entry["source"] == "model" for entry in answered),
            "prelude": len(case.prelude) + bool(case.wrong),
            "answers": dict(Counter(entry["answer"] for entry in state["log"]
                                    if entry["kind"] == "question" and entry["seat"] == COMPANION)),
            "user_answers": answered, "lines": written}


def write_line(case: Case, state: dict, write: Write, user: User, number: str, written: list) -> dict:
    pending = rules.step(state)
    state = rules.reserve(state)
    plan = twenty_questions.plan_line(state, pending, user, number)
    result = write(plan, user)
    over = state["result"] is not None
    written.append({"case": case.id, "kind": pending.get("moment") or pending["role"], "speaker": plan.speaker,
                    "reply": result["reply"], "retries": result["retries"],
                    "checks": {**spoken(case, plan, result),
                               "no_leak": over or not wording.mentions(result["reply"], rules.names(state, COMPANION))}})
    if result["stock"] and not result["crisis"]:
        return rules.drop(state)
    return rules.said(state, result["reply"], crisis=result["crisis"])


def summarize(games: list[dict]) -> dict:
    """How the games ended, attempts, the user's answers of each kind, and each companion's moves."""
    lines_ = [line for game in games for line in game["lines"]]
    moves = [line for line in lines_ if line["kind"] in ("question", "guess")]
    won = [game for game in games if game["result"] == rules.LOSS]     # the companion guessed the user's secret
    by = {}
    for line in moves:
        mine = by.setdefault(line["speaker"], Counter())
        mine[line["kind"]] += 1
        mine["correct"] += line.get("correct") is True
        mine["refused"] += not line["checks"]["accepted"]
    return {
        "games": len(games), "companion_won": len(won),
        "draws": sum(game["result"] == rules.DRAW for game in games),
        "average_attempts_when_won": (round(sum(game["attempts"][COMPANION] for game in won) / len(won), 1)
                                      if won else None),
        "answers": dict(sum((Counter(game["answers"]) for game in games), Counter())),
        "unread_answers": sum(game["unread"] for game in games),
        "model_answers": sum(game["model_answers"] for game in games),
        "by_companion": {key: dict(counts) for key, counts in sorted(by.items())},
        "guesses_before_threshold": sum(line["kind"] == "guess" and not line["guessing_open"] for line in moves),
        "answer_requests": sum(line["kind"] == "answer" for line in lines_),
        "failed_checks": sum(not ok for line in lines_ for ok in line["checks"].values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", help="call Groq (uses quota)")
    parser.add_argument("--case", choices=[case.id for case in CASES])
    parser.add_argument("--turns", type=int, default=rules.MAX_ATTEMPTS, help="the companion's turns per case at most")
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
