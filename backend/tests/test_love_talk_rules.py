"""Love Talk's rules, with no model or database: setup for one partner and a mode, scenarios from that mode in
the match's content language, the hidden choices and the reveal, what the user may do when, and what ending
erases."""
import json
from random import Random

import pytest

from app.games import GAMES
from app.games.base import IllegalMove
from app.games.love_talk import bank, rules

NOW = 1_800_000_000_000
ENGINE = GAMES["love-talk"]


def ctx(**changes) -> rules.Context:
    values = {"now": NOW, "rng": Random(1), "adult": True, "limits": rules.Limits()}
    return rules.Context(**{**values, **changes})


def started(mode="bare_minimum", language="english", partner="kiara") -> dict:
    return rules.new_state([partner], language, mode, NOW)


def showing(mode="bare_minimum", language="english", **context) -> dict:
    return rules.play(started(mode, language), rules.Next(), ctx(**context))


def chosen(state, letter="A", text="Mine, and here's why.") -> dict:
    return rules.voted(rules.reserve_vote(state, rules.PARTNER), rules.PARTNER, letter, text)


# --- Setup -------------------------------------------------------------------------------------------

def test_a_match_is_one_partner_and_one_of_the_six_modes():
    state = started("love_language", "english", "aditya")
    assert (state["players"], state["mode"], state["turn"], state["events"]) == (["user", "aditya"], "love_language", None, [])
    assert rules.moves_open(state) == ["next", "end"] and rules.phase(state) == "ready"
    for companions in ([], ["kiara", "aditya"]):
        with pytest.raises(IllegalMove) as refused:
            rules.new_state(companions, "english", "bare_minimum", NOW)
        assert refused.value.code == "invalid_players"
    for mode in (None, "", "mixed", "flags"):
        with pytest.raises(IllegalMove) as refused:
            rules.new_state(["kiara"], "english", mode, NOW)
        assert refused.value.code == "invalid_setup"
    assert ENGINE.options_of(state) == {"mode": "love_language"} and ENGINE.player_counts == (2,)


@pytest.mark.parametrize("preference, content", [("english", "english"), ("hindi", "hinglish"), ("hinglish", "hinglish"),
                                                 (None, "english"), ("tamil", "english"), ("", "english")])
def test_the_content_language_comes_from_the_preference_when_the_match_begins(preference, content):
    assert started(language=preference)["content_language"] == content


# --- Scenarios -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("mode", [mode for mode in bank.MODES if mode in bank.LABELS])
def test_a_fixed_mode_always_offers_its_own_two_labels_in_order(mode):
    for language in ("english", "hinglish"):
        state = showing(mode, language)
        turn = state["turn"]
        assert turn["options"] == list(bank.LABELS[mode]), (mode, language)
        assert bank.load().by_id(turn["question"]["id"]).mode == mode


def test_love_language_shows_its_scenarios_own_options_in_the_matchs_language():
    for language, key in (("english", "en"), ("hinglish", "hinglish"), ("hindi", "hinglish")):
        state = showing("love_language", language, rng=Random(5))
        turn = state["turn"]
        record = next(item for item in json.loads((bank.SOURCE / "love_language.json").read_text(encoding="utf-8"))
                      if item["id"] == turn["question"]["id"])
        assert turn["question"]["text"] == record["scenario"][key]
        assert turn["options"] == [record["option_a"][key], record["option_b"][key]], "A stays A in every language"
        assert state["events"][-1]["options"] == turn["options"]


def test_the_same_draw_is_the_same_scenario_in_either_language():
    english, hinglish = showing("cute_or_cringe", "english", rng=Random(9)), showing("cute_or_cringe", "hinglish", rng=Random(9))
    assert english["turn"]["question"]["id"] == hinglish["turn"]["question"]["id"]
    assert english["turn"]["question"]["text"] != hinglish["turn"]["question"]["text"]


def test_a_match_never_repeats_a_scenario_and_says_so_when_the_mode_runs_out():
    state, seen = started("sweet_or_too_much"), []
    for _ in range(500):
        state = rules.play(state, rules.Next(), ctx(rng=Random(len(seen))))
        seen.append(state["turn"]["question"]["id"])
        state = rules.play(state, rules.Skip(), ctx())
    assert len(set(seen)) == 500 and set(seen) == {item.id for item in bank.load().banks["sweet_or_too_much"].scenarios}
    with pytest.raises(IllegalMove) as finished:
        rules.play(state, rules.Next(), ctx())
    assert finished.value.code == "scenarios_exhausted"


def test_scenarios_the_account_has_seen_wait_until_the_unseen_ones_run_out():
    scenarios = bank.load().banks["romantic_or_overrated"].scenarios
    seen = {item.id: NOW - 1 for item in scenarios[:499]}
    state = showing("romantic_or_overrated", seen=seen)
    assert state["turn"]["question"]["id"] == scenarios[499].id


def test_every_scenario_is_for_adults_so_a_profile_that_isnt_an_adults_gets_none():
    with pytest.raises(IllegalMove) as refused:
        showing(adult=False)
    assert refused.value.code == "scenarios_exhausted"


def test_a_saved_round_keeps_its_words_whatever_the_preference_does_later():
    state = showing("bare_minimum", "english")
    before = (state["turn"]["question"]["text"], state["turn"]["options"])
    assert before[0] == bank.load().by_id(state["turn"]["question"]["id"]).in_language("english").scenario
    chosen_state = chosen(rules.play(state, rules.Vote("B"), ctx()))
    assert (chosen_state["turn"]["question"]["text"], chosen_state["turn"]["options"]) == before
    assert chosen_state["content_language"] == "english"


def test_a_match_saved_without_a_content_language_shows_scenarios_as_written():
    state = started("bare_minimum")
    del state["content_language"]
    state = rules.play(state, rules.Next(), ctx())
    original = bank.load().by_id(state["turn"]["question"]["id"])
    assert state["turn"]["question"]["text"] == original.scenario and original.language == "hinglish"


# --- Hidden choices and the reveal --------------------------------------------------------------------

def test_neither_choice_shows_until_both_are_in():
    state = rules.play(showing(), rules.Vote("B"), ctx())
    view = rules.view(state)
    assert view["round"]["my_choice"] == "B" and not view["round"]["revealed"] and view["round"]["choices"] == []
    assert [event["type"] for event in view["events"]] == ["question"]
    assert ENGINE.due(state) == [rules.PARTNER] and view["round"]["voters"] == [
        {"seat": 1, "status": "thinking", "can_retry": False}]
    after = chosen(showing(), "A", "Special to me.")
    assert after["turn"]["votes"]["1"]["option"] == "A"
    hidden = rules.view(after)
    assert not hidden["round"]["revealed"] and "Special to me." not in json.dumps(hidden), "the partner's words wait too"
    assert hidden["round"]["voters"] == [{"seat": 1, "status": "ready", "can_retry": False}]


def test_the_reveal_shows_both_choices_and_the_partners_reason_with_no_tally():
    state = chosen(rules.play(showing(), rules.Vote("B"), ctx()), "A", "Honestly, that's just basic care.")
    view = rules.view(state)
    assert view["round"]["revealed"] and view["round"]["choices"] == [{"seat": 0, "option": "B"},
                                                                     {"seat": 1, "option": "A", "status": "chose"}]
    assert [(event["type"], event["speaker"], event.get("option"), event.get("picked")) for event in view["events"]] == [
        ("question", 1, None, None), ("choice", 0, "B", "Special Treatment"), ("vote", 1, "A", "Bare Minimum")]
    assert view["events"][-1]["text"] == "Honestly, that's just basic care."
    assert "tally" not in view["round"] and set(view["counts"]) == {"rounds", "answered", "skipped", "talk"}
    assert view["round"]["steps"] == [{"speaker": 1, "role": "react", "optional": True}], "one reaction, to the user"
    assert view["moves"] == ["next", "skip", "end"]


def test_a_safety_reply_in_place_of_a_choice_turns_the_round_serious_with_no_reaction():
    state = rules.play(showing(), rules.Vote("A"), ctx())
    state = rules.voted(rules.reserve_vote(state, rules.PARTNER), rules.PARTNER, None, "Are you safe right now?", crisis=True)
    assert state["turn"]["serious"] and state["turn"]["steps"] == [] and state["turn"]["phase"] == "open"
    assert rules.view(state)["round"]["choices"][1] == {"seat": 1, "option": None, "status": "safety"}


def test_next_never_passes_an_open_choice_but_skip_does_and_keeps_it_hidden():
    state = showing()
    assert "next" not in rules.moves_open(state) and rules.moves_open(state) == ["vote", "skip", "end"]
    with pytest.raises(IllegalMove) as refused:
        rules.play(state, rules.Next(), ctx())
    assert refused.value.code == "not_now"
    held = rules.voted(rules.reserve_vote(state, rules.PARTNER), rules.PARTNER, "B", "Secret reason.")
    skipped = rules.play(held, rules.Skip(), ctx())
    assert skipped["turn"]["result"] == "skipped" and skipped["counts"]["skipped"] == 1
    assert skipped["turn"]["votes"]["1"] == {"status": "locked", "tries": 1, "option": None, "text": ""}
    assert "Secret reason." not in json.dumps(skipped) and rules.moves_open(skipped) == ["next", "end"]


def test_a_failed_choice_is_never_guessed_and_can_be_tried_again_until_its_tries_run_out():
    state = rules.play(showing(), rules.Vote("A"), ctx())
    state = rules.vote_failed(rules.reserve_vote(state, rules.PARTNER), rules.PARTNER)
    assert state["turn"]["votes"]["1"]["option"] is None and not state["turn"]["revealed"]
    assert rules.moves_open(state) == ["retry", "skip", "end"]
    state = rules.play(state, rules.Retry(), ctx())
    assert ENGINE.due(state) == [1]
    state = rules.vote_failed(rules.reserve_vote(state, rules.PARTNER), rules.PARTNER)
    assert rules.moves_open(state) == ["skip", "end"], "two tries, then skip"
    with pytest.raises(IllegalMove) as spent:
        rules.reserve_vote(rules.play(state, rules.Skip(), ctx()), rules.PARTNER)
    assert spent.value.code == "nothing_pending"


def test_a_choice_is_a_letter_and_counts_once():
    state = rules.reserve_vote(showing(), rules.PARTNER)
    with pytest.raises(IllegalMove) as bad:
        rules.voted(state, rules.PARTNER, "C", "Neither.")
    assert bad.value.code == "invalid_choice"
    state = rules.voted(state, rules.PARTNER, "B", "B for me.")
    with pytest.raises(IllegalMove) as twice:
        rules.voted(state, rules.PARTNER, "A", "Changed my mind.")
    assert twice.value.code == "already_voted"
    voted = rules.play(state, rules.Vote("A"), ctx())
    with pytest.raises(IllegalMove) as again:
        rules.play(voted, rules.Vote("B"), ctx())
    assert again.value.code == "not_now"


def test_a_late_choice_for_an_old_round_or_try_is_not_owed():
    state = rules.reserve_vote(showing(), rules.PARTNER)
    round_id = state["turn"]["id"]
    assert rules.owes(state, round_id, 1, 1) and not rules.owes(state, round_id, 1, 2) and not rules.owes(state, "old", 1, 1)
    assert not rules.owes(rules.play(state, rules.Skip(), ctx()), round_id, 1, 1)


def test_talking_it_over_opens_after_the_reveal_for_a_few_messages_a_round():
    state = chosen(rules.play(showing(), rules.Vote("B"), ctx()), "A")
    state = rules.drop(state)       # the reaction, given up on
    assert rules.moves_open(state) == ["next", "say", "end"]
    limits = rules.Limits()
    for number in range(limits.talks):
        state = rules.play(state, rules.Say(f"Message {number}", None), ctx())
        assert state["turn"]["steps"] == [{"speaker": 1, "role": "reply", "to": [0], "optional": False}]
        state = rules.said(rules.reserve(state), "A reply.")
    assert "say" not in rules.moves_open(state) and state["counts"]["talk"] == limits.talks


def test_next_after_the_reveal_moves_on_and_nothing_moves_on_by_itself():
    state = chosen(rules.play(showing(), rules.Vote("B"), ctx()), "A")
    assert state["turn"]["number"] == 1 and state["turn"]["phase"] == "replies"
    state = rules.play(state, rules.Next(), ctx(rng=Random(2)))
    assert state["turn"]["number"] == 2 and state["turn"]["phase"] == "voting" and state["counts"]["rounds"] == 2


# --- What is kept ------------------------------------------------------------------------------------------

def test_moves_are_stored_without_any_words_or_choices():
    for move in (rules.Next(), rules.Vote("B"), rules.Retry(), rules.Say("A private thought", None), rules.Skip(), rules.End()):
        record = rules.stored(move, 3)
        assert "A private thought" not in json.dumps(record) and "option" not in record and record["round"] == 3


def test_ending_erases_every_word_and_choice_and_keeps_counts_the_mode_and_ids():
    state = chosen(rules.play(showing("love_language"), rules.Vote("B"), ctx()), "A", "Words, every time.")
    state = rules.said(rules.reserve(state), "Wait, you picked socks?")
    scenario = state["turn"]["question"]["text"]
    ended = rules.play(state, rules.End(), ctx())
    text = json.dumps(ended, ensure_ascii=False)
    assert ended["ended"] and ended["erased"] and ended["events"] == [] and ended["digest"] == ""
    for secret in (scenario, "Words, every time.", "socks", *state["turn"]["options"]):
        assert secret not in text
    assert ended["turn"]["user"] is None and ended["turn"]["votes"]["1"]["option"] is None
    assert (ended["mode"], ended["counts"]["rounds"], ended["counts"]["answered"]) == ("love_language", 1, 1)
    assert ended["shown"] == [[state["turn"]["question"]["id"], NOW]] and rules.moves_open(ended) == []
    assert ENGINE.outcome(ended).finished and ENGINE.outcome(ended).winner is None and not hasattr(ENGINE, "result")


def test_a_list_of_matches_shows_the_mode_and_counts_only():
    state = chosen(rules.play(showing("cute_or_cringe"), rules.Vote("B"), ctx()), "A", "Hidden words.")
    assert rules.preview(state) == {"phase": "replies", "players": ["user", "kiara"], "mode": "cute_or_cringe", "round": 1,
                                    "counts": {"rounds": 1, "answered": 1, "skipped": 0, "talk": 0}}
