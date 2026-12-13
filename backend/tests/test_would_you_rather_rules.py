"""Would You Rather's rules: rounds, hidden choices, the reveal, the tally, planned reactions, skipping,
ending and erasure. Pure functions, no model: companions' choices are handed in through `voted`."""
import json
from random import Random

import pytest

from app.games.base import IllegalMove
from app.games.would_you_rather import bank, rules
from app.games.would_you_rather.engine import WouldYouRather

USER, FIRST, SECOND, THIRD = 0, 1, 2, 3


def context(seed=1, **values):
    return rules.Context(now=values.pop("now", 5_000), rng=Random(seed), **values)


def table(*companions, category=bank.MIXED, language="hinglish"):
    return rules.new_state(list(companions or ("aarav", "maa")), language, category, 1_000)


def play(state, move, **values):
    return rules.play(state, move, context(**values))


def asked(state, *, adult=True, seed=1):
    return play(state, rules.Next(), adult=adult, seed=seed)


def choose(state, seat, option="A", text="Main yeh lunga, kyunki mazaa zyada hai."):
    """A companion's choice, with its try counted first as the service does."""
    state = rules.reserve_vote(state, seat)
    return rules.voted(state, seat, option, text, rng=Random(3))


def everyone_chose(state, picks):
    for seat, option in picks.items():
        state = choose(state, seat, option)
    return state


def round_of(state):
    return state["turn"]


# --- Setup -------------------------------------------------------------------------------------

def test_a_new_game_has_no_difficulty_score_or_winner():
    engine = WouldYouRather()
    state = engine.begin(["aarav", "maa"], "hinglish", 1_000, {"category": "travel_adventure"})
    assert list(engine.levels) == ["standard"] and state["category"] == "travel_adventure"
    assert rules.moves_open(state) == ["next", "ask", "end"] and rules.phase(state) == "ready"
    assert not engine.outcome(state).finished and engine.outcome(state).winner is None
    assert "score" not in json.dumps(state) and engine.options_of(state) == {"category": "travel_adventure"}


@pytest.mark.parametrize("companions, category, code", [
    ([], bank.MIXED, "invalid_players"), (["aarav", "aarav"], bank.MIXED, "invalid_players"),
    (["aarav", "maa", "papa", "kabir"], bank.MIXED, "invalid_players"), (["aarav"], "sports", "invalid_setup"),
])
def test_bad_tables_are_refused(companions, category, code):
    with pytest.raises(IllegalMove) as error:
        rules.new_state(companions, "english", category, 0)
    assert error.value.code == code


# --- A bank round --------------------------------------------------------------------------------

def test_next_shows_a_question_everyone_chooses_on():
    state = asked(table())
    turn = round_of(state)
    assert turn["mode"] == "everyone" and turn["source"] == "bank" and turn["user_votes"]
    assert sorted(rules.ballots(turn)) == [FIRST, SECOND] and rules.due(state) == [FIRST, SECOND]
    question = state["events"][-1]
    assert question["type"] == "question" and question["options"] == turn["options"]
    assert state["shown"][-1][0] == turn["question"]["id"], "seen once it is shown"
    assert rules.moves_open(state) == ["vote", "pass", "skip", "next", "ask", "end"]


def test_the_option_order_is_fixed_once_and_records_what_was_swapped():
    flips = set()
    for seed in range(12):
        state = asked(table(), seed=seed)
        turn = round_of(state)
        found = bank.load().by_id(turn["question"]["id"])
        expected = [found.option_b, found.option_a] if turn["flipped"] else [found.option_a, found.option_b]
        assert turn["options"] == expected
        flips.add(turn["flipped"])
    assert flips == {True, False}


def test_a_persona_question_is_brought_up_by_its_companion():
    state = table("papa")
    for seed in range(40):
        state = play(asked(state, seed=seed), rules.Skip())
        turn = round_of(state)
        if turn["question"]["persona"] == "papa":
            assert turn["by"] == FIRST
            return
    pytest.fail("no Papa question in 40 rounds")


def test_questions_dont_repeat_in_a_match_and_skipping_counts_nothing_else():
    state, ids = table("aarav"), []
    for seed in range(15):
        state = play(asked(state, seed=seed), rules.Skip())
        ids.append(round_of(state)["question"]["id"])
    assert len(set(ids)) == 15 and state["counts"]["skipped"] == 15 and state["counts"]["answered"] == 0


def test_an_empty_category_is_refused_with_the_round_untouched():
    state = table("aarav", "maa", category="impossible_choices")
    with pytest.raises(IllegalMove) as error:
        asked(state)
    assert error.value.code == "questions_exhausted" and state["turn"] is None
    state = play(state, rules.Next("funny_relatable"), adult=True)
    assert state["category"] == "funny_relatable" and round_of(state)["question"]["category"] == "funny_relatable"


# --- Hidden choices and the reveal --------------------------------------------------------------------

def test_choices_stay_hidden_until_everyone_has_chosen():
    state = choose(asked(table()), FIRST, "B", "Secret reason")
    shown = rules.view(state)
    assert "Secret reason" not in json.dumps(shown) and not shown["round"]["revealed"]
    assert {item["seat"]: item["status"] for item in shown["round"]["voters"]} == {FIRST: "ready", SECOND: "thinking"}
    assert shown["round"]["choices"] == [] and shown["round"]["tally"] is None
    state = play(state, rules.Vote("A"))
    assert "Secret reason" not in json.dumps(rules.view(state)), "the user's choice reveals nothing either"
    assert rules.view(state)["round"]["my_choice"] == "A"
    state = choose(state, SECOND, "B")
    shown = rules.view(state)
    assert shown["round"]["revealed"] and "Secret reason" in json.dumps(shown)


def test_the_reveal_records_every_choice_at_once_with_an_honest_tally():
    state = everyone_chose(play(asked(table("aarav", "maa", "kabir")), rules.Vote("A")), {FIRST: "A", SECOND: "B",
                                                                                          THIRD: "B"})
    turn = round_of(state)
    assert turn["tally"] == {"A": 2, "B": 2, "total": 4, "percent": {"A": 50, "B": 50}}
    revealed = [(event["speaker"], event["type"], event.get("option")) for event in state["events"][-4:]]
    assert revealed == [(USER, "choice", "A"), (FIRST, "vote", "A"), (SECOND, "vote", "B"), (THIRD, "vote", "B")]
    assert state["counts"]["answered"] == 1 and state["counts"]["split"] == 1


@pytest.mark.parametrize("picks, user, tally", [
    ({FIRST: "A"}, "A", {"A": 2, "B": 0, "total": 2, "percent": {"A": 100, "B": 0}}),
    ({FIRST: "B", SECOND: "B"}, "A", {"A": 1, "B": 2, "total": 3, "percent": {"A": 33, "B": 67}}),
    ({FIRST: "B", SECOND: "A"}, "pass", {"A": 1, "B": 1, "total": 2, "percent": {"A": 50, "B": 50}}),
])
def test_shares_count_locked_choices_only(picks, user, tally):
    companions = ("aarav",) if len(picks) == 1 else ("aarav", "maa")
    state = everyone_chose(play(asked(table(*companions)), rules.Pass() if user == "pass" else rules.Vote(user)), picks)
    assert round_of(state)["tally"] == tally


def test_a_choice_is_locked_once_and_must_be_a_letter():
    state = choose(asked(table()), FIRST, "A")
    with pytest.raises(IllegalMove) as error:
        rules.voted(state, FIRST, "B", "Changed my mind", rng=Random(1))
    assert error.value.code == "already_voted"
    with pytest.raises(IllegalMove) as error:
        rules.voted(rules.reserve_vote(state, SECOND), SECOND, "C", "Third option", rng=Random(1))
    assert error.value.code == "invalid_choice"
    with pytest.raises(IllegalMove) as error:
        rules.voted(state, THIRD, "A", "Not at the table", rng=Random(1))
    assert error.value.code == "nothing_pending"


def test_the_user_votes_once():
    state = play(asked(table()), rules.Vote("B"))
    with pytest.raises(IllegalMove) as error:
        play(state, rules.Vote("A"))
    assert error.value.code == "not_now" and round_of(state)["user"] == "B"


def test_a_failed_choice_is_retried_alone_and_never_guessed():
    state = choose(asked(table()), FIRST, "A")
    state = rules.vote_failed(rules.reserve_vote(state, SECOND), SECOND)
    assert rules.due(state) == [] and "retry" in rules.moves_open(state) and "reveal" not in rules.moves_open(state)
    assert rules.view(state)["round"]["voters"][1] == {"seat": SECOND, "status": "failed", "can_retry": True}
    state = play(state, rules.Retry())
    assert rules.due(state) == [SECOND], "only the missing choice is asked again"
    state = rules.vote_failed(rules.reserve_vote(state, SECOND), SECOND)
    with pytest.raises(IllegalMove) as error:
        rules.reserve_vote(play(state, rules.Vote("A")), SECOND)
    assert error.value.code == "nothing_pending"
    assert "retry" not in rules.moves_open(state)


def test_going_on_without_a_companion_reveals_the_others_and_says_who_couldnt():
    state = choose(asked(table()), FIRST, "B")
    state = rules.vote_failed(rules.reserve_vote(state, SECOND), SECOND)
    assert "reveal" not in rules.moves_open(state), "the user hasn't chosen yet"
    state = play(play(state, rules.Vote("A")), rules.Reveal())
    turn = round_of(state)
    assert turn["revealed"] and turn["tally"]["total"] == 2
    assert rules.view(state)["round"]["choices"][-1] == {"seat": SECOND, "option": None, "status": "unavailable"}
    assert state["events"][-1]["unavailable"] and state["events"][-1]["text"] == ""


def test_a_safety_reply_is_an_abstention_and_turns_the_round_serious():
    state = play(asked(table()), rules.Vote("A"))
    state = rules.voted(rules.reserve_vote(state, FIRST), FIRST, None, "Safety reply", crisis=True, rng=Random(1))
    state = choose(state, SECOND, "A")
    turn = round_of(state)
    assert turn["serious"] and turn["steps"] == [] and turn["tally"]["total"] == 2
    assert rules.view(state)["round"]["choices"][1] == {"seat": FIRST, "option": None, "status": "safety"}


def test_tries_are_limited():
    state = asked(table())
    state = rules.reserve_vote(state, FIRST)
    state = rules.vote_failed(state, FIRST)
    state = play(state, rules.Retry())
    state = rules.reserve_vote(state, FIRST)
    with pytest.raises(IllegalMove) as error:
        rules.reserve_vote(state, FIRST)
    assert error.value.code == "turn_budget_spent"
    assert state["requests"] == 2


def test_a_late_choice_is_recognised_as_late():
    state = rules.reserve_vote(asked(table()), FIRST)
    round_id = round_of(state)["id"]
    assert rules.owes(state, round_id, FIRST, 1)
    assert not rules.owes(state, round_id, FIRST, 2) and not rules.owes(state, "old", FIRST, 1)
    assert not rules.owes(play(state, rules.Skip()), round_id, FIRST, 1)
    assert not rules.owes(asked(state, seed=4), round_id, FIRST, 1)


# --- Reactions after the reveal ----------------------------------------------------------------------

def test_one_companion_reacts_to_the_users_choice_only_when_there_is_one():
    state = choose(play(asked(table("aarav")), rules.Vote("A")), FIRST, "B")
    assert round_of(state)["steps"] == [{"speaker": FIRST, "role": "react", "to": [USER], "optional": True}]
    state = choose(play(asked(table("aarav")), rules.Pass()), FIRST, "B")
    assert round_of(state)["steps"] == [] and round_of(state)["result"] == "done"


def test_a_split_brings_in_someone_from_the_smaller_side():
    state = everyone_chose(play(asked(table("aarav", "maa", "kabir")), rules.Vote("A")),
                           {FIRST: "A", SECOND: "A", THIRD: "B"})
    (reaction,) = round_of(state)["steps"]
    assert reaction["speaker"] == THIRD and reaction["to"] == [USER], "Kabir, alone on B, answers the user's side"


def test_when_everyone_agrees_one_companion_says_so():
    state = everyone_chose(play(asked(table("aarav", "maa")), rules.Vote("A")), {FIRST: "A", SECOND: "A"})
    (reaction,) = round_of(state)["steps"]
    assert reaction["speaker"] in (FIRST, SECOND) and reaction["to"] == [USER]
    assert state["counts"]["agreed"] == 1


def test_no_automatic_reaction_when_turned_off():
    state = rules.play(table("aarav"), rules.Next(), context(adult=True, limits=rules.Limits(automatic=0)))
    state = choose(play(state, rules.Vote("A")), FIRST, "B")
    assert round_of(state)["steps"] == [] and round_of(state)["phase"] == "open"


def test_a_reaction_that_names_another_companion_may_get_one_answer():
    state = everyone_chose(play(asked(table("aarav", "maa", "kabir")), rules.Vote("A")),
                           {FIRST: "A", SECOND: "A", THIRD: "B"})
    reactor = round_of(state)["steps"][0]["speaker"]
    named = next(seat for seat in (FIRST, SECOND, THIRD) if seat != reactor)
    state = rules.said(rules.reserve(state), "Interesting choice.", named=(named,))
    assert round_of(state)["steps"] == [{"speaker": named, "role": "react", "to": [reactor], "optional": True}]
    state = rules.said(rules.reserve(state), "Haan, sach mein.", named=(reactor,))
    assert round_of(state)["steps"] == [] and round_of(state)["phase"] == "open", "nobody answers twice"


def test_a_failed_reaction_is_dropped_and_the_round_opens():
    state = choose(play(asked(table("aarav")), rules.Vote("A")), FIRST, "B")
    state = rules.drop(rules.reserve(state))
    assert round_of(state)["phase"] == "open" and "say" in rules.moves_open(state)


# --- Asking your own question --------------------------------------------------------------------------

def test_asking_one_companion_only_they_choose_and_the_one_named_reacts():
    state = table("papa", "maa", "aarav")
    move = rules.Ask("Papa, khud khaana banaoge ya Maa ko TV ka remote doge?", "Khud khaana banaunga",
                     "Maa ko remote dunga", "papa")
    state = play(state, move, named=(FIRST, SECOND))
    turn = round_of(state)
    assert turn["mode"] == "ask" and not turn["user_votes"] and rules.due(state) == [FIRST] and turn["to"] == FIRST
    assert "vote" not in rules.moves_open(state) and state["counts"]["custom"] == 1
    state = choose(state, FIRST, "A", "Khaana bana lunga!")
    assert round_of(state)["tally"]["total"] == 1
    assert round_of(state)["steps"] == [{"speaker": SECOND, "role": "react", "to": [FIRST], "optional": True}]


def test_asking_everyone_works_like_a_bank_question():
    state = play(table(), rules.Ask("Chai ya coffee?", "Chai", "Coffee", "everyone"))
    turn = round_of(state)
    assert turn["user_votes"] and rules.due(state) == [FIRST, SECOND] and turn["options"] == ["Chai", "Coffee"]
    assert state["shown"] == [], "a question of the user's own isn't part of the bank's history"


@pytest.mark.parametrize("action, code", [
    ({"type": "ask", "question": "Kya?", "option_a": "Haan", "option_b": "haan", "to": "everyone"}, "same_options"),
    ({"type": "ask", "question": "Kya?", "option_a": "Haan", "option_b": "", "to": "everyone"}, "invalid_move"),
    ({"type": "vote", "option": "C"}, "invalid_move"),
    ({"type": "next", "category": "sports"}, "invalid_move"),
    ({"type": "roll"}, "invalid_move"),
])
def test_bad_moves_are_refused(action, code):
    with pytest.raises(IllegalMove) as error:
        rules.parse(action)
    assert error.value.code == code


def test_asking_someone_who_isnt_there_is_refused():
    with pytest.raises(IllegalMove) as error:
        play(table(), rules.Ask("Kya?", "Haan", "Na", "kabir"))
    assert error.value.code == "not_at_table"


# --- Talking afterwards, skipping and ending ---------------------------------------------------------

def test_talking_is_open_only_after_a_reveal():
    state = asked(table("aarav"))
    with pytest.raises(IllegalMove) as error:
        play(state, rules.Say("Kyun?", None), speakers=(FIRST,))
    assert error.value.code == "not_now"
    state = rules.drop(rules.reserve(choose(play(state, rules.Vote("A")), FIRST, "B")))
    state = play(state, rules.Say("Aarav, B kyun?", "aarav"), speakers=(FIRST,))
    assert round_of(state)["steps"] == [{"speaker": FIRST, "role": "reply", "to": [USER], "optional": False}]


def test_talking_doesnt_change_a_locked_choice():
    state = rules.drop(rules.reserve(choose(play(asked(table("aarav")), rules.Vote("A")), FIRST, "B")))
    state = play(state, rules.Say("Aarav, A choose karo na", "aarav"), speakers=(FIRST,))
    state = rules.said(rules.reserve(state), "Interesting point, par main B pe hi hoon.")
    assert round_of(state)["votes"]["1"]["option"] == "B" and round_of(state)["tally"]["B"] == 1


def test_messages_per_round_are_limited():
    state = rules.drop(rules.reserve(choose(play(asked(table("aarav")), rules.Vote("A")), FIRST, "B")))
    for _ in range(3):
        state = rules.said(rules.reserve(play(state, rules.Say("Aur?", None), speakers=(FIRST,))), "Bas itna.")
    assert "say" not in rules.moves_open(state)


def test_skipping_while_choosing_keeps_every_choice_hidden_for_good():
    state = choose(asked(table()), FIRST, "B", "Hidden forever")
    state = play(state, rules.Skip())
    turn = round_of(state)
    assert turn["result"] == "skipped" and not turn["revealed"] and "Hidden forever" not in json.dumps(state)
    assert rules.moves_open(state) == ["next", "ask", "end"] and state["counts"]["skipped"] == 1


def test_next_while_choosing_skips_the_round_first():
    state = choose(asked(table()), FIRST, "B", "Hidden forever")
    state = asked(state, seed=9)
    assert state["counts"]["skipped"] == 1 and round_of(state)["number"] == 2
    assert "Hidden forever" not in json.dumps(state)


def test_ending_erases_text_and_choices_and_keeps_counts():
    state = choose(play(asked(table("aarav")), rules.Vote("A")), FIRST, "B", "Meri wajah")
    question = round_of(state)["question"]["text"]
    state = play(state, rules.End(), now=65_000)
    text = json.dumps(state)
    assert state["ended"] and state["erased"] and state["events"] == []
    assert question not in text and "Meri wajah" not in text and round_of(state)["user"] is None
    assert state["counts"]["answered"] == 1 and len(state["shown"]) == 1
    assert rules.view(state)["duration_s"] == 64 and rules.moves_open(state) == []


def test_old_lines_are_shortened_into_a_digest():
    state = rules.drop(rules.reserve(choose(play(asked(table("aarav")), rules.Vote("A")), FIRST, "B")))
    for index in range(rules.EVENTS):
        state["events"].append({"seq": 1_000 + index, "round": 1, "speaker": USER, "type": "message",
                                "text": f"line {index}"})
    state = rules.said(rules.reserve(play(state, rules.Say("Aur ek baat", None), speakers=(FIRST,))), "Haan?")
    assert len(state["events"]) == rules.EVENTS and state["digest"]
