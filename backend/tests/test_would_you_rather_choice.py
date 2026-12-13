"""The decision contract: one reply carries the choice and its explanation, the checker refuses a reply without
a letter, and what each companion is told to choose with: its own way of deciding, the options as data and
nobody else's choice."""
import dataclasses
import json
from random import Random

import pytest
from langchain_core.messages import HumanMessage

from app.games.would_you_rather import bank, rules
from app.graph.context import TurnContext
from app.graph.nodes.checker import review_reply
from app.graph.nodes.respond import build_system_prompt, parse_turn
from app.personas import social
from app.personas.registry import CHARACTERS
from app.services import would_you_rather as service

START = 1_800_000_000_000
CHOICE = ("Live by the sea", "Live in the hills")


def prompt(choice=()):
    return build_system_prompt({"persona": "papa", "messages": [HumanMessage("Your turn")]}, TurnContext(choice=choice))


def test_a_choosing_turn_asks_for_the_letter_and_quotes_the_options_as_data():
    asked, plain = prompt(CHOICE), prompt()
    assert 'selected_option ("A" or "B")' in asked and 'A: "Live by the sea"; B: "Live in the hills"' in asked
    for rule in ("Select exactly one option independently", "Do not select randomly, automatically agree with the user",
                 "Do not invent a third option", "Do not invent personal memories"):
        assert rule in asked
    assert "selected_option" not in plain and "Would You Rather" not in plain


@pytest.mark.parametrize(("given", "kept"), [("A", "A"), ("B", "B"), ("C", None), ("a", None), (None, None), (1, None)])
def test_only_a_or_b_is_kept_from_the_reply(given, kept):
    turn, _ = parse_turn(json.dumps({"reply": "Hills, for the quiet.", "crisis": False, "selected_option": given}))
    assert turn.reply == "Hills, for the quiet." and turn.selected_option == kept


def test_the_checker_asks_again_for_a_reply_without_a_letter():
    context = TurnContext(choice=CHOICE)
    state = {"draft": "Hills, for the quiet.", "intent": "casual", "messages": [HumanMessage("Your turn")]}
    assert "selected_option" in review_reply(state, context)
    assert review_reply({**state, "selected_option": "B"}, context) == ""
    assert review_reply(state, TurnContext()) == "", "other turns never need a letter"


# --- How each companion decides --------------------------------------------------------------

def test_every_companion_has_its_own_way_of_deciding():
    assert set(social.DECIDERS) == set(CHARACTERS)
    told = {key: social.decides(key) for key in CHARACTERS}
    assert len(set(told.values())) == len(told)
    assert all(text.startswith(f"How {CHARACTERS[key].name} tends to weigh a choice") and "not rules" in text
               for key, text in told.items())


def table(*companions, category=bank.MIXED, adult=True):
    state = rules.new_state(list(companions), "english", category, START)
    return rules.play(state, rules.Next(None), rules.Context(now=START, rng=Random(3), adult=adult))


def custom(*companions, to="everyone", text="Chai or coffee forever?", named=(), serious=False):
    state = rules.new_state(list(companions), "english", bank.MIXED, START)
    return rules.play(state, rules.Ask(text, "Chai", "Coffee", to),
                      rules.Context(now=START, rng=Random(3), adult=True, named=named, serious=serious))


def test_a_companion_chooses_with_its_own_reasoning_and_sees_nobodys_choice():
    state = table("papa", "maa")
    state = rules.play(state, rules.Vote("B"), rules.Context(now=START, rng=Random(3)))
    state = rules.voted(rules.reserve_vote(rules.reserve_vote(state, 1), 2), 1, "A", "Because of the mango.",
                        rng=Random(3))
    plan = service.plan_choice(state, 2, None, "turn")
    cue, options = plan.context.cue, state["turn"]["options"]
    assert plan.speaker == "maa" and plan.choice == tuple(options) and plan.message.startswith("[From the game")
    assert social.decides("maa") in cue and social.decides("papa") not in cue
    assert json.dumps(state["turn"]["question"]["text"], ensure_ascii=False) in cue
    assert all(json.dumps(option, ensure_ascii=False) in cue for option in options)
    told = json.dumps(dataclasses.asdict(plan), ensure_ascii=False)
    assert "mango" not in told and "the user chose" not in told and "Papa chose" not in told


def test_a_heavy_dilemma_is_framed_as_fiction_and_a_romantic_one_as_play():
    heavy = table("kabir", category="impossible_choices")
    romantic = table("aarav", category="love_romance")
    assert social.CHOICE_SCENARIOS["fictional_dilemma"] in service.choice_cue(heavy, 1, "english")
    assert social.SCENARIOS["romantic_question"] in service.choice_cue(romantic, 1, "english")
    assert social.CHOICE_SCENARIOS["fictional_dilemma"] not in service.choice_cue(romantic, 1, "english")


def test_the_users_own_question_is_the_message_and_the_one_it_names_is_kept_in_mind():
    state = custom("papa", "maa", to="papa", text="Papa, would you rather cook for Maa or travel with her?",
                   named=(1, 2))
    plan = service.plan_choice(state, 1, None, "turn")
    assert plan.message == "Papa, would you rather cook for Maa or travel with her?\nA: Chai\nB: Coffee"
    assert state["turn"]["involved"] == [2] and "Maa" in plan.context.cue
    assert "The user asked you this question, and only you choose." in plan.context.cue


def test_after_the_reveal_a_line_knows_every_choice_and_that_none_can_change():
    state = table("papa", "maa", "aarav")
    for seat in (1, 2, 3):
        state = rules.reserve_vote(state, seat)
    state = rules.play(state, rules.Vote("A"), rules.Context(now=START, rng=Random(3)))
    for seat, letter in ((1, "A"), (2, "A"), (3, "B")):
        state = rules.voted(state, seat, letter, f"Reason {seat}.", rng=Random(3))
    pending = rules.step(state)
    cue = service.line_cue(state, pending, "english", ())
    assert pending["speaker"] == 3 and "you chose B" in cue and "the user chose A" in cue and "Papa chose A" in cue
    assert social.CHOICE_SCENARIOS["locked_choice"] in cue
    assert social.CHOICE_SCENARIOS["revealed_disagreement"] in cue and social.SCENARIOS["group_disagreement"] in cue


def test_a_shared_conversation_line_shows_what_each_choice_was():
    state = table("papa")
    state = rules.play(state, rules.Vote("B"), rules.Context(now=START, rng=Random(3)))
    state = rules.voted(rules.reserve_vote(state, 1), 1, "A", "Mango season, obviously.", rng=Random(3))
    options = state["turn"]["options"]
    lines = [line.text for line in service.lines_of(state)]
    assert lines[0].startswith("Would you rather: ") and f"A: {options[0]} / B: {options[1]}" in lines[0]
    assert lines[1:] == [f"(chose B: {options[1]})", f"(chose A: {options[0]}) Mango season, obviously."]
