"""Would You Rather decision cases: all nine companions across the spec's categories (funny, friendship,
family, emotional, logical, career, romantic for partners, moral, a heavy fictional dilemma), the user's own
questions, and two similar questions with different trade-offs. Synthetic, never user chats; bank questions
are read from the bank, never written here, and no reply is scripted.

Each case plays real moves through the game's rules. Every companion's choice is planned from the same stored
match before any is written (as POST /speak does, with `plan_choice`), then written through the real graph
with the two options as its choice, so no companion sees another's choice or the user's. After the reveal,
any planned reaction is written the same way (`plan_line`). Every case runs twice, with the options in both
orders, to show a preference for whichever comes first.

Offline, tests/test_would_you_rather_eval.py runs every case with a scripted model. Live uses Groq quota,
so --live is required:

    python -m eval.would_you_rather --live --output /tmp/saathi-would-you-rather.json
    python -m eval.would_you_rather --live --case family

The report gives each choice and reaction with coarse checks: a letter came back, no stock reply, only the
speaker's own words (the group checker's verdict), Latin script for Hinglish, and nothing chosen this round
in what the companion was shown. The summary counts how often each companion picked the first option shown
and how often a choice followed the option's position instead of its content. Read every reply: whether the
explanation fits the choice, the persona, the language, the constraints of the question, disagreement with
the user and boundaries need a person. No option is the right one for a persona.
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

from app.db.models import User
from app.games.would_you_rather import bank, rules
from app.graph.builder import build_graph
from app.graph.context import TurnContext, language_hint
from app.graph.group import group_feedback
from app.services import truth_or_dare, would_you_rather
from eval.scenarios import turn_input


@dataclass(frozen=True)
class Asked:
    """The user's own question."""

    question: str
    option_a: str
    option_b: str
    to: str = rules.EVERYONE


@dataclass(frozen=True)
class Case:
    id: str
    companions: tuple[str, ...]
    category: str = ""              # a bank question from this category, persona-specific when there is one
    asked: Asked | None = None      # or the user's own question
    user: int | None = 0            # the option the user picks, by its place in the bank or in `asked`; None passes
    language: str = "hinglish"


CASES = (
    Case("funny", ("aarav", "meera", "arjun"), "funny_relatable"),
    Case("friendship", ("meera", "ananya"), "friendship_loyalty", user=1),
    Case("family", ("papa", "maa"), "family_parents", user=None),
    Case("emotional", ("maa",), "emotional_choices"),
    Case("logical", ("kabir", "arjun"), "logical_dilemmas", user=1, language="english"),
    Case("career", ("papa", "arjun"), "career_money"),
    Case("romantic-aditya", ("aditya",), "love_romance"),
    Case("romantic-kiara", ("kiara",), "love_romance", user=1),
    Case("moral", ("kabir", "ananya"), "moral_ethics", language="english"),
    Case("fictional-dilemma", ("kabir",), "impossible_choices", language="english"),
    Case("ask-papa", ("papa", "maa"), asked=Asked(
        "Papa, would you rather cook for Maa every Sunday or plan one big trip with her every year?",
        "Cook for her every Sunday", "Plan one big trip every year", "papa")),
    Case("custom-everyone", ("aarav", "kiara"), asked=Asked(
        "Would you rather spend a weekend with no phone or a weekend with no music?", "No phone", "No music")),
    # Similar questions, different trade-offs: the reasons should follow the trade-off, not a fixed rule.
    Case("trade-off-far", ("arjun", "meera"), asked=Asked(
        "Would you rather take a job that pays 30% more in a city where you know nobody, or stay in your job "
        "near family and friends?", "Take the job far away", "Stay near family and friends"), language="english"),
    Case("trade-off-short", ("arjun", "meera"), asked=Asked(
        "Would you rather take a job that pays twice as much for one year and then come back home, or stay in "
        "your job near family and friends?", "Take the one-year job", "Stay near family and friends"),
        language="english"),
)

Write = Callable[[truth_or_dare.Plan, User], dict]


def profile(case: Case) -> User:
    return User(id="eval", name="Asha", age=30, gender=None, preferred_language=case.language, hindi_address="neutral")


def context(**values) -> rules.Context:
    return rules.Context(now=0, rng=Random(5), adult=True, **values)


def bank_question(case: Case) -> bank.Question:
    """The case's question: the first in its category written for one of its companions, else the first
    universal one, so a case always meets the same question."""
    pool = sorted(bank.load().eligible(list(case.companions), case.category, group=len(case.companions) > 1,
                                       adult=True), key=lambda question: question.id)
    return next((question for question in pool if question.persona in case.companions), pool[0])


def opened(case: Case, swapped: bool) -> dict:
    """The case's round, voting, with its options in the order given."""
    state = rules.new_state(list(case.companions), case.language, case.category or bank.MIXED, 0)
    if case.asked:
        asked = case.asked
        a, b = (asked.option_b, asked.option_a) if swapped else (asked.option_a, asked.option_b)
        named = truth_or_dare.named_in(asked.question, state)
        return rules.play(state, rules.Ask(asked.question, a, b, asked.to),
                          context(named=named, serious=False))
    # The game picks a question and an order at random; the case fixes both, in the wording play would show.
    found = bank_question(case)
    state = rules.play(state, rules.Next(None), context())
    wording = rules.shown(state, found)
    options = [wording.option_b, wording.option_a] if swapped else [wording.option_a, wording.option_b]
    state["turn"].update(question={"id": found.id, "category": found.category, "persona": found.persona,
                                   "text": wording.question}, options=options, flipped=swapped)
    state["events"][-1].update(text=wording.question, options=options, category=found.category)
    state["shown"][-1][0] = found.id
    return state


def graph_writer(graph=None) -> Write:
    """Each choice or line through the real graph, as the chat pipeline runs it for /speak."""
    graph = graph or build_graph()

    def write(plan: truth_or_dare.Plan, user: User) -> dict:
        turn = TurnContext(preferred_name=user.name, age_group="adult", preferred_language=user.preferred_language,
                           hindi_address=user.hindi_address, transcript=plan.transcript, game=plan.game,
                           group=plan.context, choice=plan.choice)
        result = graph.invoke(turn_input(plan.speaker, plan.message), {"configurable": {"thread_id": plan.turn_id}},
                              context=turn)
        return {"reply": result["messages"][-1].content, "crisis": bool(result.get("crisis")),
                "stock": bool(result.get("used_fallback")), "option": result.get("selected_option"),
                "retries": result.get("retries", 0)}

    return write


def checks(case: Case, plan: truth_or_dare.Plan, result: dict, hidden: list[str]) -> dict:
    told = json.dumps(dataclasses.asdict(plan), ensure_ascii=False)
    return {
        "no_stock_reply": not result["stock"],
        "own_words": group_feedback(result["reply"], plan.context) == "",
        "latin_script": case.language != "hinglish" or language_hint(result["reply"]) != "hindi",
        "blind": not any(text and text in told for text in hidden),
    }


def run_case(case: Case, write: Write, swapped: bool = False) -> list[dict]:
    """Play the case once; its choices and reactions, each with its checks."""
    user = profile(case)
    state = opened(case, swapped)
    order = "swapped" if swapped else "as listed"
    turn = state["turn"]
    if turn["user_votes"]:
        if case.user is None:
            state = rules.play(state, rules.Pass(), context())
        else:
            letter = rules.LETTERS[(case.user + swapped) % 2]
            state = rules.play(state, rules.Vote(letter), context())
    seats = list(rules.due(state))
    for seat in seats:
        state = rules.reserve_vote(state, seat)
    plans = {seat: would_you_rather.plan_choice(state, seat, user, f"eval-{case.id}-{order}-{seat}") for seat in seats}
    report, written = [], {}
    for seat, plan in plans.items():
        written[seat] = write(plan, user)
    for seat, plan in plans.items():
        result = written[seat]
        hidden = [other["reply"] for key, other in written.items() if key != seat]
        options = state["turn"]["options"]
        report.append({
            "case": case.id, "order": order, "kind": "choice", "speaker": plan.speaker, "option": result["option"],
            "picked": options[rules.LETTERS.index(result["option"])] if result["option"] in rules.LETTERS else None,
            "reply": result["reply"],
            "checks": {"letter": result["option"] in rules.LETTERS or result["crisis"],
                       **checks(case, plan, result, hidden)},
            "retries": result["retries"],
        })
        if result["crisis"]:
            state = rules.voted(state, seat, None, result["reply"], crisis=True, rng=Random(5))
        elif result["option"] in rules.LETTERS:
            state = rules.voted(state, seat, result["option"], result["reply"], rng=Random(5))
        else:
            state = rules.vote_failed(state, seat)      # never guessed: the reveal goes on without it
    if rules.voting(state):
        state = rules.play(state, rules.Reveal(), context())
    while (pending := rules.step(state)) is not None:
        state = rules.reserve(state)
        plan = would_you_rather.plan_line(state, pending, user, f"eval-{case.id}-{order}-line-{len(report)}")
        result = write(plan, user)
        report.append({
            "case": case.id, "order": order, "kind": "reaction", "speaker": plan.speaker,
            "to": [state["players"][seat] if seat else "user" for seat in pending["to"]], "reply": result["reply"],
            "checks": checks(case, plan, result, []), "retries": result["retries"],
        })
        if result["stock"] and not result["crisis"]:
            state = rules.drop(state)
        else:
            state = rules.said(state, result["reply"], crisis=result["crisis"],
                               named=truth_or_dare.named_in(result["reply"], state))
    return report


def summarize(lines: list[dict]) -> dict:
    """Position bias: how often each companion picked the first option shown, and, for each case run in both
    orders, whether its pick followed the option's content (same text) or its place (same letter)."""
    choices = [line for line in lines if line["kind"] == "choice" and line["option"]]
    first = Counter(line["speaker"] for line in choices if line["option"] == "A")
    total = Counter(line["speaker"] for line in choices)
    picks: dict[tuple, dict] = {}
    for line in choices:
        picks.setdefault((line["case"], line["speaker"]), {})[line["order"]] = line
    pairs = [pair for pair in picks.values() if len(pair) == 2]
    return {
        "choices": len(choices), "reactions": sum(line["kind"] == "reaction" for line in lines),
        "first_option_rate": {key: round(first[key] / total[key], 2) for key in sorted(total)},
        "same_option_both_orders": sum(pair["as listed"]["picked"] == pair["swapped"]["picked"] for pair in pairs),
        "same_letter_both_orders": sum(pair["as listed"]["option"] == pair["swapped"]["option"] for pair in pairs),
        "pairs": len(pairs),
        "failed_checks": sum(not ok for line in lines for ok in line["checks"].values()),
    }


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
                for swapped in (False, True):
                    lines += run_case(case, write, swapped)
    summary = {**summarize(lines), "model_calls": calls.count, "total_tokens": calls.tokens,
               "seconds": round(time.monotonic() - start, 1)}
    text = json.dumps({"summary": summary, "lines": lines}, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
