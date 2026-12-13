"""Truth or Dare's rules: turns, who asks, planned steps, budgets, skipping, ending and erasure.
Pure functions, no model: companion lines are handed in through `said`."""
import json
from random import Random

import pytest

from app.games.base import IllegalMove
from app.games.truth_or_dare import bank, rules
from app.games.truth_or_dare.engine import TruthOrDare

PAPA, MAA, THIRD = 1, 2, 3


def context(seed=1, **values):
    return rules.Context(now=values.pop("now", 5_000), rng=Random(seed), **values)


def table(*companions, language="hinglish"):
    return rules.new_state(list(companions or ("papa", "maa")), language, 1_000)


def turn_of(state, seat, seed=1):
    """Start a turn for `seat`, as the shuffled cycle would."""
    state = json.loads(json.dumps(state))
    state["cycle"] = [seat]
    return rules.play(state, rules.Spin(), context(seed))


def speak(state, text="Theek hai.", *, crisis=False, named=()):
    """The next planned step, said, with its attempt counted first as the service does."""
    return rules.said(rules.reserve(state), text, crisis=crisis, named=named)


def users_truth(state, **values):
    return rules.play(turn_of(state, rules.USER), rules.Choose("truth"), context(**values))


# --- Setup ---------------------------------------------------------------------------------

@pytest.mark.parametrize("companions", [[], ["papa", "maa", "aarav", "meera"], ["papa", "papa"]])
def test_one_to_three_different_companions(companions):
    with pytest.raises(IllegalMove) as error:
        rules.new_state(companions, "hinglish", 0)
    assert error.value.code == "invalid_players"


def test_a_new_game_waits_for_the_first_spin_with_nothing_said():
    state = table()
    view = rules.view(state, 1_000)
    assert (view["phase"], view["moves"], view["events"], view["turn"]) == ("ready", ["spin", "end"], [], None)
    assert view["counts"] == {"turns": 0, "truths": 0, "dares": 0, "skipped": 0, "talk": 0}


def test_engine_registration_has_no_difficulty_and_no_winner():
    engine = TruthOrDare()
    assert (engine.key, engine.player_counts, list(engine.levels), engine.talks) == (
        "truth-or-dare", (2, 3, 4), ["standard"], True)
    assert engine.outcome(table()).winner is None
    with pytest.raises(IllegalMove):
        engine.choose_move(table(), 1, "standard", "", Random(1))


# --- Turn order ----------------------------------------------------------------------------

def test_everyone_plays_once_a_cycle_and_nobody_twice_running():
    state, order = table("papa", "maa", "aarav"), []
    for seed in range(40):
        state = rules.play(state, rules.Spin(), context(seed))
        order.append(state["turn"]["active"])
        state = rules.play(state, rules.Skip(), context(seed))
    for start in range(0, 40, 4):
        assert sorted(order[start:start + 4]) == [0, 1, 2, 3]
    assert all(a != b for a, b in zip(order, order[1:]))


def test_a_companions_turn_starts_with_its_own_pick():
    state = turn_of(table(), PAPA)
    turn, event = state["turn"], state["events"][-1]
    assert turn["kind"] in rules.KINDS and turn["phase"] == rules.CHALLENGE
    assert (event["type"], event["speaker"], event["kind"]) == ("pick", PAPA, turn["kind"]) and event["text"]
    assert rules.moves_open(state) == ["challenge", "delegate", "skip", "end"]


def test_delegating_needs_another_companion():
    state = turn_of(table("papa"), PAPA)
    assert "delegate" not in rules.moves_open(state)
    with pytest.raises(IllegalMove) as error:
        rules.play(state, rules.Delegate(None), context())
    assert error.value.code == "not_now"


# --- The user's turn: a bank prompt, chosen locally ---------------------------------------

def test_the_users_truth_comes_from_the_bank_with_a_local_intro():
    state = users_truth(table())
    event, turn = state["events"][-1], state["turn"]
    prompt = bank.load().by_id(event["prompt"])
    assert prompt.persona == state["players"][turn["asker"]] and prompt.type == "truth" and prompt.group_safe
    assert (event["type"], event["text"], event["source"], event["to"]) == ("challenge", prompt.text, "bank", [0])
    assert event["intro"] and turn["phase"] == rules.RESPOND and state["shown"] == [[prompt.id, 5_000]]
    assert rules.step(state) is None and rules.moves_open(state) == ["respond", "skip", "end"]


def test_askers_take_turns_fairly():
    state, askers = table("papa", "maa", "aarav"), []
    for _ in range(6):
        state = users_truth(state)
        askers.append(state["turn"]["asker"])
        state = rules.play(state, rules.Skip(), context())
    assert sorted(askers) == [1, 1, 2, 2, 3, 3]


def test_a_partner_never_asks_from_the_bank_in_a_group():
    state = table("kiara", "aarav")
    for seed in range(5):
        state = rules.play(users_truth(state, seed=seed, adult=True), rules.Skip(), context())
    assert {bank.load().by_id(prompt_id).persona for prompt_id, _ in state["shown"]} == {"aarav"}


def test_no_prompt_is_repeated_in_a_match_and_running_out_is_explained():
    state = table("papa")
    ids = [prompt.id for prompt in bank.load().eligible("papa", "truth", group=False, adult=True)]
    state["shown"] = [[prompt_id, 1] for prompt_id in ids[:-1]]
    state = users_truth(state)
    assert state["events"][-1]["prompt"] == ids[-1]
    state = rules.play(state, rules.Skip(), context())
    with pytest.raises(IllegalMove) as error:
        users_truth(state)
    assert error.value.code == "prompts_exhausted"
    assert rules.play(turn_of(state, rules.USER), rules.Choose("dare"), context())["turn"]["kind"] == "dare"


def test_the_accounts_history_steers_the_choice():
    ids = [prompt.id for prompt in bank.load().eligible("papa", "truth", group=False, adult=True)]
    seen = {prompt_id: 1 for prompt_id in ids[1:]}
    assert users_truth(table("papa"), seen=seen)["events"][-1]["prompt"] == ids[0]


def test_the_asker_answers_the_user_and_someone_named_may_add_a_word():
    state = users_truth(table())
    asker = state["turn"]["asker"]
    other = MAA if asker == PAPA else PAPA
    state = rules.play(state, rules.Respond("Sach bolun toh mujhe sabka khana pasand hai"), context(named=(other,)))
    assert state["events"][-1]["type"] == "answer" and state["turn"]["answered"]
    assert state["turn"]["steps"] == [{"speaker": asker, "role": rules.FOLLOW_UP, "to": [0], "optional": False},
                                      {"speaker": other, "role": rules.REACT, "to": [0], "optional": True}]
    assert rules.moves_open(state) == ["skip", "end"]
    state = speak(state, "Achha laga sunke.")
    assert rules.moves_open(state) == ["skip", "spin", "end"]      # only an optional line is left
    state = speak(state, "Mera khana sabse achha hai, maan lo.")
    assert (state["turn"]["result"], state["turn"]["phase"], state["counts"]["truths"]) == ("done", rules.OPEN, 1)
    assert rules.moves_open(state) == ["spin", "say", "end"]


def test_a_serious_answer_gets_a_reply_and_no_banter():
    state = users_truth(table())
    state = rules.play(state, rules.Respond("I feel very alone lately"), context(named=(PAPA, MAA), serious=True))
    assert [item["role"] for item in state["turn"]["steps"]] == [rules.FOLLOW_UP]
    assert speak(state)["turn"]["serious"]


# --- A companion's turn --------------------------------------------------------------------

def test_the_users_challenge_is_performed_by_the_companion_whose_turn_it_is():
    state = turn_of(table(), PAPA)
    state = rules.play(state, rules.Challenge("Apni sabse funny bachpan ki yaad batao"), context())
    assert state["events"][-1]["source"] == "user" and state["events"][-1]["to"] == [PAPA]
    assert state["turn"]["steps"] == [{"speaker": PAPA, "role": rules.PERFORM, "to": [0], "optional": False}]
    state = speak(state, "Ek baar main school se bhaag gaya tha.")
    assert state["turn"]["result"] == "done" and state["counts"]["turns"] == 1


def test_a_challenge_that_drags_in_another_companion_gets_their_reaction_then_a_comeback():
    state = turn_of(table(), PAPA)
    state["turn"]["kind"] = "dare"
    state = rules.play(state, rules.Challenge("Maa ki cooking ko roast karo"), context(named=(MAA,)))
    assert [(item["speaker"], item["role"], item["optional"]) for item in state["turn"]["steps"]] == [
        (PAPA, rules.PERFORM, False), (MAA, rules.REACT, False), (PAPA, rules.COMEBACK, True)]
    state = speak(state, "Tumhari dal mein namak ka andaza hamesha adventure hota hai.")
    assert rules.step(state)["to"] == [PAPA]           # Maa answers what Papa actually said
    state = speak(state, "Aur tumhari chai mein cheeni ka andaza?")
    state = speak(state, "Haar maan li, ji.")
    assert [event["type"] for event in state["events"][-3:]] == ["answer", "reaction", "reaction"]
    assert state["turn"]["result"] == "done" and rules.step(state) is None


def test_a_delegated_challenge_is_written_then_performed_then_reacted_to():
    state = rules.play(turn_of(table(), PAPA), rules.Delegate(None), context())
    assert state["turn"]["steps"] == [{"speaker": MAA, "role": rules.ASK, "to": [PAPA], "optional": False}]
    state = speak(state, "Papa ji, apni pehli cycle ki kahani sunaiye?")
    assert state["events"][-1]["type"] == "challenge" and state["events"][-1]["source"] == "companion"
    assert [(item["speaker"], item["role"]) for item in state["turn"]["steps"]] == [
        (PAPA, rules.PERFORM), (MAA, rules.REACT)]


def test_a_delegated_challenge_naming_a_third_companion_brings_them_in_instead_of_a_comeback():
    state = turn_of(table("papa", "maa", "aarav"), PAPA)
    state["turn"]["kind"] = "dare"
    state = rules.play(state, rules.Delegate("maa"), context())
    state = speak(state, "Aarav ko ek life advice do, filmy style mein.", named=(THIRD,))
    assert [(item["speaker"], item["role"]) for item in state["turn"]["steps"]] == [
        (PAPA, rules.PERFORM), (THIRD, rules.REACT)]


def test_delegating_to_someone_away_from_the_table_is_refused():
    with pytest.raises(IllegalMove) as error:
        rules.play(turn_of(table(), PAPA), rules.Delegate("aarav"), context())
    assert error.value.code == "not_at_table"


def test_someone_a_reply_brings_up_may_answer_once():
    state = turn_of(table("papa", "maa", "aarav"), PAPA)
    state = rules.play(state, rules.Challenge("Apna favourite gaana batao"), context())
    state = speak(state, "Aarav ko pata hai, woh mera gaana roz sunta hai.", named=(THIRD,))
    assert rules.step(state) == {"speaker": THIRD, "role": rules.REACT, "to": [PAPA], "optional": True}
    state = speak(state, "Haan, aur main ab bhi ignore karta hoon.", named=(PAPA,))
    assert rules.step(state) is None


# --- Budgets -------------------------------------------------------------------------------

def test_failed_attempts_use_the_budget_and_optional_lines_go_when_it_runs_out():
    state = turn_of(table(), PAPA)
    state["turn"]["kind"] = "dare"
    state = rules.play(state, rules.Challenge("Maa ko ek joke sunao"), context(named=(MAA,)))
    state = rules.reserve(state)                       # failed
    state = speak(state, "Ek joke: main.")             # the retry succeeds
    assert state["turn"]["budget"] == {"used": 2, "limit": 3} and rules.step(state)["role"] == rules.REACT
    state = speak(state, "Bahut purana joke.")
    assert rules.step(state) is None and state["turn"]["result"] == "done"     # no budget for the comeback


def test_a_required_line_without_budget_leaves_the_turn_stuck_until_skipped():
    state = turn_of(table(), PAPA)
    state = rules.play(state, rules.Challenge("Kuch sach batao"), context())
    state = rules.reserve(rules.reserve(rules.reserve(state)))      # three failed attempts
    with pytest.raises(IllegalMove) as error:
        rules.reserve(state)
    assert error.value.code == "turn_budget_spent"
    assert rules.view(state)["turn"]["stuck"]
    state = rules.play(state, rules.Skip(), context())
    assert state["turn"]["result"] == "skipped" and state["counts"]["skipped"] == 1


def test_the_view_shows_no_counts_or_limits_for_replies():
    view = rules.view(users_truth(table()), 6_000)
    assert {"budget", "talks", "talk_limit", "replies_left", "talks_left"}.isdisjoint(view["turn"])
    assert view["turn"]["stuck"] is False


# --- Talking once a turn is done -----------------------------------------------------------

def finished_turn(state=None):
    state = rules.play(turn_of(state or table("papa", "maa", "aarav"), PAPA), rules.Challenge("Kuch sach batao"),
                       context())
    return speak(state)


def test_the_user_can_keep_talking_with_a_fresh_small_budget():
    state = finished_turn()
    state = rules.play(state, rules.Say("Sab log kya sochte ho?", "everyone"), context(speakers=(MAA, THIRD)))
    assert state["events"][-1]["to"] == ["everyone"] and state["counts"]["talk"] == 1
    assert [(item["speaker"], item["optional"]) for item in state["turn"]["steps"]] == [(MAA, False), (THIRD, True)]
    assert state["turn"]["budget"] == {"used": 0, "limit": 2}
    state = speak(speak(state))
    assert rules.moves_open(state) == ["spin", "say", "end"] and state["counts"]["turns"] == 1


def test_talk_stops_after_the_turns_limit():
    state = finished_turn()
    for _ in range(3):
        state = speak(rules.play(state, rules.Say("Aur?", None), context(speakers=(MAA,))))
    assert "say" not in rules.moves_open(state)
    with pytest.raises(IllegalMove) as error:
        rules.play(state, rules.Say("Aur?", None), context(speakers=(MAA,)))
    assert error.value.code == "not_now"


def test_a_message_needs_someone_at_the_table_to_answer():
    with pytest.raises(IllegalMove) as error:
        rules.play(finished_turn(), rules.Say("Hello", None), context(speakers=()))
    assert error.value.code == "not_at_table"


def test_a_crisis_line_ends_the_banter():
    state = rules.play(finished_turn(), rules.Say("Sab bekaar lagta hai", "everyone"),
                       context(speakers=(MAA, THIRD), serious=True))
    assert len(state["turn"]["steps"]) == 1
    state = rules.said(rules.reserve(state), "Please reach out to someone you trust.", crisis=True)
    assert state["events"][-1]["crisis"] and state["turn"]["serious"] and rules.step(state) is None


# --- Skipping ------------------------------------------------------------------------------

def test_skipping_a_challenge_costs_nothing_and_a_companion_lets_it_go():
    state = rules.play(users_truth(table()), rules.Skip(), context())
    assert state["events"][-1]["type"] == "skip" and state["events"][-1]["text"]
    assert (state["turn"]["result"], state["counts"]["skipped"]) == ("skipped", 1)
    assert rules.moves_open(state) == ["spin", "end"]


def test_skipping_after_answering_counts_the_turn_and_adds_no_skip_line():
    state = users_truth(table())
    state = rules.play(state, rules.Respond("Mera jawab yeh hai"), context())
    state = rules.play(state, rules.Skip(), context())
    assert state["events"][-1]["type"] == "answer"
    assert (state["turn"]["result"], state["counts"]["truths"], state["counts"]["skipped"]) == ("done", 1, 0)


def test_spinning_past_optional_lines_finishes_the_turn():
    state = users_truth(table())
    state = rules.play(state, rules.Respond("Papa ki baatein yaad aati hain"), context(named=(PAPA, MAA)))
    state = speak(state)
    state = rules.play(state, rules.Spin(), context(3))
    assert state["counts"]["turns"] == 1 and state["turn"]["number"] == 2


def test_spinning_is_refused_mid_challenge():
    with pytest.raises(IllegalMove) as error:
        rules.play(users_truth(table()), rules.Spin(), context())
    assert error.value.code == "not_now"


def test_steps_can_only_be_said_or_dropped_when_planned():
    state = users_truth(table())
    for change in (lambda: rules.said(state, "hi"), lambda: rules.drop(state), lambda: rules.reserve(state)):
        with pytest.raises(IllegalMove) as error:
            change()
        assert error.value.code == "nothing_pending"
    state = rules.play(state, rules.Respond("Haan"), context())
    with pytest.raises(IllegalMove):
        rules.drop(state)                               # the asker's reply is required


# --- Ending and erasure --------------------------------------------------------------------

def test_ending_erases_everything_said_and_keeps_counts_and_prompt_ids():
    state = users_truth(table())
    state = rules.play(state, rules.Respond("Mera secret answer"), context())
    state = speak(state, "Waah!")
    shown = list(state["shown"])
    state = rules.play(state, rules.End(), context(now=65_000))
    assert state["ended"] and state["erased"] and state["events"] == [] and state["digest"] == ""
    assert state["shown"] == shown and state["counts"]["truths"] == 1
    assert "Mera secret" not in json.dumps(state)
    view = rules.view(state)
    assert (view["phase"], view["moves"], view["duration_s"]) == ("ended", [], 64)
    with pytest.raises(IllegalMove) as error:
        rules.play(state, rules.Spin(), context())
    assert error.value.code == "match_finished"


def test_ending_mid_challenge_doesnt_count_it():
    state = rules.play(users_truth(table()), rules.End(), context())
    assert state["counts"]["turns"] == 0 and state["turn"]["steps"] == []


def test_old_lines_fold_into_a_short_digest():
    state = finished_turn(table("papa", "maa", "aarav"))
    for number in range(rules.EVENTS):
        rules._record(state, rules.USER, "message", f"line {number} " + "x" * 200)
    assert len(state["events"]) == rules.EVENTS and "/ the user: Kuch sach batao / papa: Theek hai." in state["digest"]
    assert len(state["digest"]) <= rules.DIGEST_CHARS and rules.view(state)["earlier"]


# --- Moves on the wire ---------------------------------------------------------------------

@pytest.mark.parametrize("action, move", [
    ({"type": "spin"}, rules.Spin()),
    ({"type": "choose", "kind": "dare"}, rules.Choose("dare")),
    ({"type": "challenge", "text": "  Gaana gao  "}, rules.Challenge("Gaana gao")),
    ({"type": "delegate", "companion": None}, rules.Delegate(None)),
    ({"type": "say", "text": "hi", "to": "everyone"}, rules.Say("hi", "everyone")),
    ({"type": "skip"}, rules.Skip()),
])
def test_moves_parse(action, move):
    assert rules.parse(action) == move


@pytest.mark.parametrize("action", [{"type": "choose", "kind": "both"}, {"type": "respond", "text": "  "},
                                    {"type": "spin_again"}, "spin", {"type": "delegate", "companion": 4}])
def test_bad_moves_are_refused(action):
    with pytest.raises(IllegalMove):
        rules.parse(action)


def test_saved_moves_keep_no_text():
    assert rules.stored(rules.Respond("Mera sach"), 4) == {"type": "respond", "turn": 4, "chars": 9}


def test_moves_never_change_the_state_they_are_given():
    state = users_truth(table())
    before = json.dumps(state, sort_keys=True)
    rules.play(state, rules.Respond("Haan"), context())
    rules.play(state, rules.End(), context())
    assert json.dumps(state, sort_keys=True) == before
