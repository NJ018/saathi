"""What companions say during Ludo: coverage, languages, matching events, and staying quiet."""
import re
from random import Random

import pytest

from app.games.base import Outcome, Played
from app.games.ludo import commentary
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
        speaker, event = commentary.choose([step(1, "six", "released"), step(2, "safe")], TABLE, PLAYING, record,
                                           version, rng)
        reaction, record = react(speaker or "aarav", event, "english", record, version, rng)
        spoken += reaction is not None
    assert 10 <= spoken <= 60


def test_ludo_lines_are_found_in_the_users_language_and_rotate():
    rng = Random(0)
    first = choose_line("kabir", "ludo_captured", "hindi", [], rng)
    second = choose_line("kabir", "ludo_captured", "hindi", [first.line_id], rng)
    assert DEVANAGARI.search(first.text) and second.text != first.text
    assert choose_line("kabir", "ludo_captured", "french", [], rng).language == "english"
