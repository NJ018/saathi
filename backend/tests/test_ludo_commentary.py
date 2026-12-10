"""What companions say during Ludo: coverage, languages, matching events, and staying quiet."""
import re
from random import Random

import pytest

from app.games.base import Outcome, Played
from app.games.ludo import commentary
from app.games.ludo import state as position
from app.games.ludo.rules import move, roll
from app.games.personalities import PERSONALITIES, style_for
from app.games.reactions import LANGUAGES, MAJOR, choose_line, react
from app.games.ludo.strategies import STYLES
from app.personas.registry import CHARACTERS

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
TABLE = {1: "aarav", 2: "maa"}
PLAYING = Outcome(False)
QUIET = {"last": {"version": 1}}


def step(seat, *facts, **event):
    return Played(state={}, move=None, seat=seat, facts=frozenset(facts), event=event)


def choose(*steps, outcome=PLAYING, record=QUIET, version=20, seed=1, companions=TABLE):
    return where(*steps, outcome=outcome, record=record, version=version, seed=seed, companions=companions)[:2]


def where(*steps, outcome=PLAYING, record=QUIET, version=20, seed=1, companions=TABLE):
    """As `choose`, with the index of the step the line is about."""
    return commentary.choose(list(steps), companions, outcome, record, version, Random(seed))


@pytest.mark.parametrize("character", list(CHARACTERS))
def test_every_character_has_lines_for_every_moment(character):
    assert set(commentary.LINES[character]) == set(commentary.EVENTS)
    for event, banks in commentary.LINES[character].items():
        assert set(banks) == set(LANGUAGES)
        for language, options in banks.items():
            assert options and len(set(options)) == len(options), (event, language)
            for line in options:
                assert line.strip() and len(line) <= 120, line
                assert bool(DEVANAGARI.search(line)) is (language == "hindi"), line


def test_lines_differ_between_characters():
    for event in commentary.EVENTS:
        english = [commentary.LINES[key][event]["english"] for key in CHARACTERS]
        assert len(set(english)) == len(english), event


def test_every_character_has_a_ludo_style_and_unknown_ones_play_steady():
    assert {item.ludo for item in PERSONALITIES.values()} == set(STYLES)
    assert style_for("aarav", "ludo") == "hunter" and style_for("aarav", "tic-tac-toe") == "attacking"
    assert style_for("nobody", "ludo") == "steady"


@pytest.mark.parametrize("steps, expected", [
    ([step(1, "captured", "again", captured=[{"seat": 0, "token": 2}])], ("aarav", "ludo_capture_user")),
    ([step(0, "captured", "again", captured=[{"seat": 2, "token": 2}])], ("maa", "ludo_captured")),
    ([step(2, "captured", "again", captured=[{"seat": 1, "token": 0}])], ("maa", "ludo_capture_rival")),
    ([step(1, "captured", captured=[{"seat": 0, "token": 1}, {"seat": 2, "token": 1}])],
     ("aarav", "ludo_capture_user")),
    ([step(1, "home", "again")], ("aarav", "ludo_token_home")),
    ([step(1, "safe"), step(2, "home", "again")], ("maa", "ludo_token_home")),
    ([step(1, "home", "again"), step(2, "captured", captured=[{"seat": 0, "token": 0}])], ("maa", "ludo_capture_user")),
])
def test_the_biggest_moment_in_a_request_is_the_one_mentioned(steps, expected):
    assert choose(*steps) == expected


def test_companions_mention_the_users_moments():
    speaker, event = choose(step(0, "home", "again"))
    assert speaker in TABLE.values() and event == "ludo_user_home"
    speaker, event = choose(step(0, "home", "finished"), outcome=Outcome(False, ranking=(0,)))
    assert speaker in TABLE.values() and event == "ludo_user_finished"


def test_a_finishing_companion_is_spoken_for_by_the_table():
    seen = {choose(step(1, "home", "finished"), outcome=Outcome(False, ranking=(1,)), seed=seed)
            for seed in range(30)}
    assert seen == {("aarav", "ludo_finished"), ("maa", "ludo_rival_finished")}


def test_the_result_is_spoken_by_the_winner():
    assert choose(step(0, "over"), outcome=Outcome(True, 2, ranking=(2, 0, 1))) == ("maa", "companion_won")
    assert choose(step(0, "over"), outcome=Outcome(True, 0, ranking=(0, 2, 1))) == ("aarav", "human_won")


@pytest.mark.parametrize("fact, event", [("six", "ludo_six"), ("released", "ludo_release"), ("safe", "ludo_safe"),
                                         ("missed_home", "ludo_missed_home")])
def test_small_moments_wait_for_a_quiet_table(fact, event):
    late = {choose(step(1, fact), seed=seed) for seed in range(30)}
    assert late == {("aarav", event), (None, None)}
    soon = {choose(step(1, fact), record={"last": {"version": 18}}, seed=seed) for seed in range(30)}
    assert soon == {(None, None)}
    assert {choose(step(0, fact), seed=seed) for seed in range(30)} == {(None, None)}


def test_captures_speak_at_once_and_homes_wait_a_moment():
    just_spoke = {"last": {"version": 19}}
    assert choose(step(1, "home"), record=just_spoke) == (None, None)
    assert choose(step(1, "captured", captured=[{"seat": 0, "token": 0}]), record=just_spoke) == (
        "aarav", "ludo_capture_user")
    assert commentary.ALWAYS <= MAJOR and not commentary.MINOR & MAJOR


def test_an_ordinary_move_says_nothing():
    assert choose(step(1), step(2, "no_move"), step(0)) == (None, None)


def test_a_whole_run_of_turns_is_mostly_silent():
    record, spoken, rng = {}, 0, Random(4)
    for version in range(1, 301):
        speaker, event, _ = commentary.choose([step(1, "six", "released"), step(2, "safe")], TABLE, PLAYING, record,
                                           version, rng)
        reaction, record = react(speaker or "aarav", event, "english", record, version, rng)
        spoken += reaction is not None
    assert 10 <= spoken <= 60


def test_the_same_small_remark_is_not_repeated_straight_away():
    said = {"last": {"version": 1}, "recent": ["aarav.ludo_user_stuck.hindi.0"]}
    stuck = {choose(step(0, "no_move"), record=said, seed=seed, companions={1: "aarav"}) for seed in range(30)}
    assert stuck == {(None, None)}
    others = {choose(step(0, "no_move"), record=said, seed=seed) for seed in range(60)}
    assert others == {("maa", "ludo_user_stuck"), (None, None)}
    since = {**said, "recent": [*said["recent"], "maa.ludo_six.hindi.0", "aarav.ludo_safe.hindi.0"]}
    assert ("aarav", "ludo_user_stuck") in {choose(step(0, "no_move"), record=since, seed=seed) for seed in range(30)}
    # A capture always gets an answer, even the same one.
    captured = step(0, "captured", captured=[{"seat": 1, "token": 0}])
    assert choose(captured, record={"last": {"version": 19}, "recent": ["aarav.ludo_captured.hindi.0"]}) == (
        "aarav", "ludo_captured")


def test_a_line_says_which_step_it_is_about():
    captured = step(2, "captured", captured=[{"seat": 0, "token": 0}])
    assert where(step(1), step(1, "six"), captured, step(1, "safe")) == ("maa", "ludo_capture_user", 2)
    assert where(step(1), step(2, "over"), outcome=Outcome(True, 2, ranking=(2, 0, 1))) == ("maa", "companion_won", 1)
    assert where(step(1)) == (None, None, None)


def test_a_companion_looks_forward_to_a_bonus_roll():
    seen = {where(step(1, "six"), step(1, "released", "again"), seed=seed) for seed in range(60)}
    assert seen == {(None, None, None), ("aarav", "ludo_six", 0), ("aarav", "ludo_release", 1),
                    ("aarav", "ludo_extra_turn", 1)}


@pytest.mark.parametrize("fact", ["no_move", "third_six"])
def test_a_companion_may_encourage_the_user_after_a_lost_turn(fact):
    seen = {choose(step(0, fact), seed=seed) for seed in range(60)}
    assert seen == {(None, None), ("aarav", "ludo_user_stuck"), ("maa", "ludo_user_stuck")}
    assert {choose(step(0, fact, "again"), seed=seed) for seed in range(30)} == {(None, None)}, "they roll again"


def test_a_captured_companion_may_answer_the_one_who_did_it():
    captured = step(2, "captured", "again", captured=[{"seat": 1, "token": 0}])
    assert {choose(captured, seed=seed) for seed in range(60)} == {("maa", "ludo_capture_rival"),
                                                                   ("aarav", "ludo_rival_captured")}


def user_moves(tokens, die):
    state = position.new_state(0, "red", (None, "medium", "medium"))
    state.update(tokens=tokens)
    return move(roll(state, 0, die).state, 0, 0)


def test_only_a_companion_in_reach_mentions_a_risky_move():
    far = user_moves([[3, -1, -1, -1], [20, -1, -1, -1], [5, -1, -1, -1]], 2)
    assert {choose(far, seed=seed) for seed in range(60)} == {(None, None)}
    risky = user_moves([[17, -1, -1, -1], [3, -1, -1, -1], [10, -1, -1, -1]], 2)   # green's 3 is square 16
    assert {choose(risky, seed=seed) for seed in range(60)} == {(None, None), ("aarav", "ludo_user_risky")}
    safe = user_moves([[19, -1, -1, -1], [5, -1, -1, -1], [10, -1, -1, -1]], 2)    # square 21 is starred
    assert {choose(safe, seed=seed) for seed in range(60)} == {(None, None)}


def test_ludo_lines_are_found_in_the_users_language_and_rotate():
    rng = Random(0)
    first = choose_line("kabir", "ludo_captured", "hindi", [], rng)
    second = choose_line("kabir", "ludo_captured", "hindi", [first.line_id], rng)
    assert DEVANAGARI.search(first.text) and second.text != first.text
    assert choose_line("kabir", "ludo_captured", "french", [], rng).language == "english"
