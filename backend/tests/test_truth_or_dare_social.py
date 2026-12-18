"""How companions behave together: profiles, pair styles, signals, scenarios, and what each line is told."""
from itertools import combinations
from random import Random

import pytest

from app.games.truth_or_dare import rules
from app.personas import social
from app.personas.registry import CHARACTERS
from app.services import truth_or_dare

SPEC_SIGNALS = {"happiness", "excitement", "nostalgia", "surprise", "playful embarrassment", "friendly sarcasm",
                "harmless teasing", "appreciation", "disagreement", "curiosity", "confusion", "disappointment",
                "empathy", "serious conversation", "humorous comeback", "respectful silence"}
SPEC_SCENARIOS = {"friendly_teasing", "unexpected_truth", "funny_dare", "challenged_by_companion", "compliment",
                  "friendly_disagreement", "embarrassing_situation", "unexpected_joke", "companions_answer",
                  "user_skipped", "companion_skipped", "callback", "misunderstanding", "serious_user_response",
                  "romantic_question", "family_banter", "group_disagreement", "absent_companion"}


def context(**values):
    return rules.Context(now=1_000, rng=Random(1), **values)


def challenged(companions, active, text, kind="truth", named=()):
    state = rules.new_state(list(companions), "hinglish", 0)
    state["cycle"] = [active]
    state = rules.play(state, rules.Spin(), context())
    state["turn"]["kind"] = kind
    return rules.play(state, rules.Challenge(text), context(named=named))


def scenarios(state, away=()):
    return truth_or_dare.scenario(state, rules.step(state), truth_or_dare.latest(state, ("challenge",)), away)


# --- The data ------------------------------------------------------------------------------

def test_every_companion_has_a_full_profile():
    assert set(social.PROFILES) == set(CHARACTERS)
    for key, found in social.PROFILES.items():
        assert all(value.strip() for value in vars(found).values()), key


def test_every_pair_of_companions_has_a_style_and_it_is_symmetric():
    for a, b in combinations(CHARACTERS, 2):
        assert social.pair(a, b) == social.pair(b, a)
        assert frozenset({CHARACTERS[a].category_key, CHARACTERS[b].category_key}) in social.PAIRS, (a, b)


def test_pairs_invent_no_shared_history_or_romance():
    for found in social.PAIRS.values():
        assert found.limits.strip()
    assert "no romance" in social.pair("aarav", "kiara").limits
    assert "jealousy" in social.pair("kiara", "aditya").limits
    assert "no invented anniversaries" in social.pair("papa", "maa").limits


def test_the_spec_signals_and_scenarios_are_all_there():
    assert set(social.SIGNALS) == SPEC_SIGNALS
    assert SPEC_SCENARIOS <= set(social.SCENARIOS)


def test_forms_of_address_follow_the_registry():
    assert "ji" in social.address("papa", "maa", "hinglish") and "ji" in social.address("aarav", "papa", "hinglish")
    assert "“जी”" in social.address("papa", "maa", "hindi") and "“जी”" in social.address("aarav", "papa", "hindi")
    # “ji” is Hindi and Hinglish; in English a parent figure is called by name.
    assert social.address("papa", "maa", "english") == "Maa" and social.address("aarav", "papa", "english") == "Papa"
    for language in ("english", "hinglish", "hindi"):
        assert social.address("aarav", "kiara", language) == "Kiara"
        assert social.address("aarav", "ananya", language) == CHARACTERS["ananya"].name


def test_a_description_covers_only_the_companions_present():
    text = social.describe("aarav", ["kiara"], "hinglish")
    assert text.startswith("How Aarav plays in a group") and "With Kiara:" in text
    assert "With Papa" not in text and "(call them Kiara)" not in text


# --- Scenarios for each line ---------------------------------------------------------------

def test_scenario_a_aarav_answers_about_kiara_and_she_reacts():
    state = challenged(("aarav", "kiara"), 1, "Aarav, do you think Kiara likes me?", named=(2,))
    assert [(item["speaker"], item["role"]) for item in state["turn"]["steps"]] == [(1, "perform"), (2, "react")]
    found = scenarios(state)
    assert found[0] == "unexpected_truth" and "romantic_question" in found
    state = rules.said(rules.reserve(state), "Mujhe lagta hai usse tere saath masti pasand hai.")
    assert scenarios(state)[0] == "companions_answer" and "romantic_question" in scenarios(state)


def test_scenario_c_papa_teases_maa_as_family_banter():
    state = challenged(("papa", "maa"), 1, "Tell Maa that she is getting old", kind="dare", named=(2,))
    assert scenarios(state)[:1] == ["funny_dare"] and "family_banter" in scenarios(state)
    state = rules.said(rules.reserve(state), "Sunti ho ji, umar ho chali hai.")
    assert scenarios(state)[0] == "friendly_teasing" and "family_banter" in scenarios(state)


def test_scenario_d_a_companions_challenge_and_its_argument():
    state = challenged(("aarav", "kabir"), 2, "Explain why gaming deserves to be an Olympic sport")
    state["turn"]["source"] = "companion"
    assert scenarios(state)[:2] == ["challenged_by_companion", "friendly_disagreement"]


@pytest.mark.parametrize("text, expected", [
    ("Maa ko ek compliment do", "compliment"),
    ("Apna sabse awkward moment batao", "embarrassing_situation"),
    ("Ek joke sunao", "unexpected_joke"),
])
def test_a_challenges_words_hint_at_the_moment(text, expected):
    assert expected in scenarios(challenged(("papa", "maa"), 1, text))


def test_a_group_reaction_to_a_debate_is_a_group_disagreement():
    state = challenged(("aarav", "kabir", "meera"), 1, "Kabir se debate karo: chai ya coffee?", named=(2,))
    state = rules.said(rules.reserve(state), "Chai, obviously.")
    assert {"friendly_disagreement", "group_disagreement"} <= set(scenarios(state))


def test_a_tender_answer_asks_for_warmth_first():
    state = rules.new_state(["papa", "maa"], "hinglish", 0)
    state["cycle"] = [0]
    state = rules.play(rules.play(state, rules.Spin(), context()), rules.Choose("truth"), context())
    asker = state["turn"]["asker"]
    other = 2 if asker == 1 else 1
    state = rules.play(state, rules.Respond("Mujhe dadi ki bahut yaad aati hai"), context(named=(other,)))
    assert scenarios(state)[:2] == ["user_answer", "tender_answer"]
    state = rules.said(rules.reserve(state), "Dadi ki baatein sunao kabhi.")
    assert scenarios(state)[:2] == ["user_answer", "tender_answer"], "the one who joins in answers the user too"


def test_an_opinion_question_invites_differing_views():
    state = challenged(("aarav", "meera"), 1, "Chai better hai ya coffee? Convince us")
    assert "friendly_disagreement" in scenarios(state)


def test_a_serious_answer_is_only_serious():
    state = rules.new_state(["papa", "maa"], "hinglish", 0)
    state["cycle"] = [0]
    state = rules.play(rules.play(state, rules.Spin(), context()), rules.Choose("truth"), context())
    state = rules.play(state, rules.Respond("I feel very alone"), context(serious=True))
    assert scenarios(state) == ["serious_user_response"]


def test_an_absent_companion_is_named_as_absent():
    state = challenged(("papa", "maa"), 1, "Kabir ke baare mein batao")
    assert "absent_companion" in scenarios(state, away=("Kabir",))


# --- What a line is told -------------------------------------------------------------------

def test_the_cue_carries_the_step_the_moment_and_the_pair_styles():
    state = challenged(("papa", "maa"), 1, "Tell Maa that she is getting old", kind="dare", named=(2,))
    state = rules.said(rules.reserve(state), "Sunti ho ji, umar ho chali hai.")
    plan = truth_or_dare.plan_for(rules.reserve(state), rules.step(state), None, "turn-0001")
    cue = plan.context.cue
    assert plan.speaker == "maa" and "Papa just spoke" in cue and "warm humour that never degrades" in cue
    # The user wrote the dare in English, so the table speaks English though the match began in Hinglish, and
    # Papa is called by name: “ji” is for Hindi and Hinglish turns.
    assert "With Papa: warm and familiar" in cue and "“ji”" not in cue and "Write in english" in cue
    assert plan.message.startswith("[From the game, not the user") and "Reply in English" in plan.message
    assert plan.language == "english"
    assert plan.transcript[-1] == {"role": "companion", "speaker": "Papa", "text": "Sunti ho ji, umar ho chali hai."}


def test_a_written_challenge_avoids_earlier_ones():
    state = challenged(("papa", "maa", "aarav"), 1, "Apna pehla scooter yaad karo")
    state = rules.said(rules.reserve(state), "Bajaj Chetak!")
    state = rules.play(state, rules.Spin(), context())
    state["cycle"], state["turn"]["active"], state["turn"]["phase"], state["turn"]["kind"] = [], 3, rules.CHALLENGE, "dare"
    state = rules.play(state, rules.Delegate("maa"), context())
    cue = truth_or_dare.instruction(state, rules.step(state), "hinglish", ())
    assert '"Apna pehla scooter yaad karo"' in cue and "Write one dare for Aarav" in cue


def test_the_game_context_has_no_scores():
    state = challenged(("papa", "maa"), 1, "Kuch bhi")
    text = truth_or_dare.game_context(state)
    assert "Nobody scores points or wins" in text and "Turn 1, Papa's, a truth." in text
