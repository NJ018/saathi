"""What the partner is told: its choice is made in a game of Love Talk (and Would You Rather's still in Would You
Rather), with its own persona and way of deciding, the mode, the scenario and both options as data, and never
the user's choice; after the reveal it knows both choices and that a difference is part of the fun."""
from random import Random

import pytest
from langchain_core.messages import HumanMessage

from app.games import GAMES
from app.games.love_talk import rules
from app.graph.context import TurnContext
from app.graph.nodes.respond import build_system_prompt
from app.personas import social
from app.services import love_talk

NOW = 1_800_000_000_000
ENGINE = GAMES["love-talk"]


def prompt(**context):
    return build_system_prompt({"persona": "kiara", "messages": [HumanMessage("Your turn")]}, TurnContext(**context))


def ctx(**changes):
    return rules.Context(**{"now": NOW, "rng": Random(4), "adult": True, "limits": rules.Limits(), **changes})


def open_round(partner="kiara", mode="bare_minimum", language="english", user=None):
    state = rules.play(rules.new_state([partner], language, mode, NOW), rules.Next(), ctx())
    if user:
        state = rules.play(state, rules.Vote(user), ctx())
    return rules.reserve_vote(state, rules.PARTNER)


def test_the_choice_is_made_in_a_game_of_love_talk_and_would_you_rather_keeps_its_own_name():
    love = prompt(choice=("Bare Minimum", "Special Treatment"), choice_game="Love Talk")
    rather = prompt(choice=("Live by the sea", "Live in the hills"))
    assert "your own choice in a game of Love Talk" in love and "Would You Rather" not in love
    assert "your own choice in a game of Would You Rather" in rather
    assert 'A: "Bare Minimum"; B: "Special Treatment"' in love and 'selected_option ("A" or "B")' in love


@pytest.mark.parametrize("partner", ["kiara", "aditya"])
def test_each_partner_chooses_as_itself_with_the_mode_scenario_and_options_and_never_the_users_choice(partner):
    state = open_round(partner, "love_language", user="B")
    plan = love_talk.plan_choice(state, rules.PARTNER, None, "t")
    cue, turn = plan.context.cue, state["turn"]
    assert plan.speaker == partner and plan.choice == tuple(turn["options"]) and plan.choice_game == "Love Talk"
    assert social.decides(partner) in cue and "The mode is Love Language" in cue
    assert turn["question"]["text"] in cue and all(option in cue for option in turn["options"])
    assert "their choice hasn't been revealed" in cue and "don't pick to please or to oppose them" in cue
    assert "user chose" not in cue and "B:" in cue
    everything = " ".join((cue, plan.message, plan.game, str(plan.transcript), plan.context.earlier))
    assert "chose B" not in everything and "Vote" not in everything
    assert plan.message.startswith("[From the game, not the user") and plan.language == "english"


@pytest.mark.parametrize("partner", ["kiara", "aditya"])
def test_the_users_choice_changes_nothing_in_what_the_partner_is_asked(partner):
    """The whole request for the partner's choice (its message, conversation, earlier summary, cue, game line,
    options, language and system prompt) comes out the same whether the user has chosen nothing, A or B, with
    an earlier round revealed and talked over. So no part of it can carry the user's choice."""
    earlier = rules.voted(open_round(partner, user="B"), rules.PARTNER, "A", "Basic care, honestly.")
    earlier = rules.said(rules.reserve(earlier), "Wait, special treatment? Since when?")
    earlier = rules.play(earlier, rules.Say("Since always, obviously.", None), ctx())
    earlier = rules.said(rules.reserve(earlier), "Fair, I'll allow it.")
    second = rules.play(earlier, rules.Next(), ctx(rng=Random(9)))
    asked = []
    for user in (None, "A", "B"):
        state = rules.play(second, rules.Vote(user), ctx()) if user else second
        plan = love_talk.plan_choice(rules.reserve_vote(state, rules.PARTNER), rules.PARTNER, None, "t")
        system = build_system_prompt({"persona": partner, "messages": [HumanMessage(plan.message)]}, TurnContext(
            game=plan.game, group=plan.context, transcript=plan.transcript, choice=plan.choice,
            choice_game=plan.choice_game, language=plan.language))
        asked.append((plan, system))
    assert asked[0] == asked[1] == asked[2]
    plan, system = asked[0]
    assert "Since always, obviously." in system, "the earlier round's talk is there"
    assert second["turn"]["question"]["text"] in system and "(chose B: Special Treatment)" in system


def test_the_partners_cue_keeps_the_game_light_and_free_of_jealousy_or_tests_of_love():
    cue = love_talk.plan_choice(open_round(), rules.PARTNER, None, "t").context.cue
    for rule in ("not a serious talk about your relationship", "jealousy, possessiveness, exclusivity",
                 "never a hint that agreeing proves love or that disagreeing is a problem between you",
                 "Nobody scores points, wins or is right"):
        assert rule in cue


def test_after_the_reveal_the_partner_knows_both_choices_and_holds_its_own():
    state = rules.voted(open_round(user="B"), rules.PARTNER, "A", "Basic care, honestly.")
    pending = rules.step(state)
    cue = love_talk.plan_line(rules.reserve(state), pending, None, "t").context.cue
    assert 'the user chose B ("Special Treatment"); you chose A ("Bare Minimum")' in cue
    assert social.CHOICE_SCENARIOS["revealed_disagreement"] in cue and social.CHOICE_SCENARIOS["locked_choice"] in cue
    assert "React in your own voice to the user's choice" in cue
    assert "Your reason is already shown above under your name, so don't restate it" in cue
    assert "Basic care, honestly." not in cue, "the reason is in the conversation, not repeated in the cue"


def test_the_shared_conversation_shows_the_card_and_each_choice():
    state = rules.voted(open_round(user="B"), rules.PARTNER, "A", "Basic care, honestly.")
    lines = love_talk.lines_of(state)
    assert lines[0].text.startswith("Love Talk, Bare Minimum or Special Treatment: ")
    assert lines[0].text.endswith("(A: Bare Minimum / B: Special Treatment)")
    assert [line.text for line in lines[1:]] == ["(chose B: Special Treatment)", "(chose A: Bare Minimum) Basic care, honestly."]


def test_the_partner_answers_in_the_users_language_not_the_scenarios():
    state = rules.voted(open_round(user="B"), rules.PARTNER, "A", "Basic care.")
    state = rules.drop(state)
    state = rules.play(state, rules.Say("Arre yaar, tumhe sach mein aisa lagta hai?", None), ctx())
    plan = love_talk.plan_line(rules.reserve(state), rules.step(state), None, "t")
    assert plan.language == "hinglish" and plan.message == "Arre yaar, tumhe sach mein aisa lagta hai?"
    assert state["content_language"] == "english"
