"""What companions say during Chess: coverage, languages, matching events, and staying quiet."""
import re
from random import Random

import pytest

from app.games.base import Outcome, Played
from app.games.chess import commentary
from app.games.reactions import LANGUAGES, MAJOR, choose_line, react
from app.personas.registry import CHARACTERS

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
TABLE = {1: "aarav"}
PLAYING = Outcome(False)
QUIET = {"last": {"version": 1}}
USER, COMPANION = 0, 1


def step(seat, *facts, taken=None):
    event = {"type": "move", **({"captured": {"piece": taken, "square": "e5"}} if taken else {})}
    return Played(state={}, move=None, seat=seat, facts=frozenset(facts), event=event)


def choose(one, outcome=PLAYING, record=QUIET, version=20, seed=1):
    speaker, event, _ = commentary.choose([one], TABLE, outcome, record, version, Random(seed))
    return speaker and event


@pytest.mark.parametrize("character", list(CHARACTERS))
def test_every_companion_has_lines_for_every_moment(character):
    assert set(commentary.LINES[character]) == set(commentary.EVENTS)
    for event, banks in commentary.LINES[character].items():
        assert set(banks) == set(LANGUAGES)
        assert len({len(options) for options in banks.values()}) == 1, event
        for language, options in banks.items():
            assert options and len(set(options)) == len(options), (event, language)
            for line in options:
                assert line.strip() and len(line) <= 120, line
                assert bool(DEVANAGARI.search(line)) is (language == "hindi"), line


def test_lines_differ_between_companions():
    for event in commentary.EVENTS:
        for language in LANGUAGES:
            found = [commentary.LINES[key][event][language] for key in CHARACTERS]
            assert len(set(found)) == len(found), (event, language)


def test_lines_stay_kind():
    unkind = re.compile(r"\b(?:loser|stupid|idiot|pathetic|useless|bad at|terrible|blunder)\b", re.I)
    for banks in commentary.LINES.values():
        for event in banks.values():
            assert not any(unkind.search(line) for options in event.values() for line in options)


@pytest.mark.parametrize("one, event", [
    (step(COMPANION, "captured", taken="queen"), "chess_took_queen"),
    (step(USER, "captured", taken="queen"), "chess_lost_queen"),
    (step(COMPANION, "promoted"), "chess_promoted"),
    (step(USER, "promoted", "check"), "chess_user_promoted"),
    (step(USER, "draw_refused"), "chess_draw_declined"),
    (step(COMPANION, "check"), "chess_check"),
    (step(USER, "check", "captured", taken="rook"), "chess_checked"),
    (step(COMPANION, "castled"), "chess_castled"),
    (step(USER, "castled"), "chess_user_castled"),
    (step(COMPANION, "user_slipped"), "chess_user_slip"),
    (step(COMPANION, "user_shone", "captured", taken="pawn"), "chess_user_strong"),
    (step(COMPANION, "user_slipped", "captured", taken="queen"), "chess_took_queen"),
])
def test_the_biggest_moment_in_a_move_is_the_one_mentioned(one, event):
    assert choose(one) == event


@pytest.mark.parametrize("one, outcome, event", [
    (step(COMPANION, "mate", "check"), Outcome(True, COMPANION), "chess_checkmate"),
    (step(USER, "mate", "check", "captured", taken="queen"), Outcome(True, USER), "chess_checkmated"),
    (step(USER, "draw"), Outcome(True), "chess_draw"),
    (step(USER, "resigned"), Outcome(True, COMPANION), "chess_resigned"),
])
def test_the_end_of_the_game_always_gets_a_line(one, outcome, event):
    assert choose(one, outcome, record={"last": {"version": 19}}) == event


def test_an_ordinary_move_says_nothing():
    assert choose(step(COMPANION)) is None and choose(step(USER)) is None


def test_small_moments_wait_for_a_quiet_table():
    just_spoke = {"last": {"version": 18}}
    assert choose(step(COMPANION, "check"), record=just_spoke) is None
    assert choose(step(COMPANION, "captured", taken="knight"), record=just_spoke) is None
    assert choose(step(COMPANION, "captured", taken="queen"), record=just_spoke) == "chess_took_queen"
    later = {choose(step(COMPANION, "captured", taken="knight"), seed=seed) for seed in range(30)}
    assert later == {"chess_took", None}


def test_the_same_small_remark_is_not_repeated_straight_away():
    said = {"last": {"version": 1}, "recent": ["aarav.chess_check.english.0"]}
    assert choose(step(COMPANION, "check"), record=said) is None
    assert choose(step(COMPANION, "check", "castled"), record=said) == "chess_castled"
    promoted = {"last": {"version": 19}, "recent": ["aarav.chess_promoted.english.0"]}
    assert choose(step(COMPANION, "promoted"), record=promoted) == "chess_promoted"


def test_the_users_first_move_may_be_greeted():
    greeted = {choose(step(USER, "first_move"), record={"last": {"version": 1}}, version=3, seed=seed)
               for seed in range(30)}
    assert greeted == {"human_first_move", None}
    assert choose(step(COMPANION, "opening", "first_move")) is None


def test_a_busy_game_is_mostly_silent():
    record, spoken, rng = {}, 0, Random(4)
    for version in range(2, 122):
        one = step(version % 2, "captured", "check", taken="knight")
        speaker, event, _ = commentary.choose([one], TABLE, PLAYING, record, version, rng)
        reaction, record = react(speaker or "aarav", event, "english", record, version, rng)
        spoken += reaction is not None
    assert 10 <= spoken <= 32


def test_big_moments_outrank_the_shared_quiet_rule():
    assert commentary.ALWAYS <= MAJOR and not commentary.MINOR & MAJOR
    line = choose_line("maa", "chess_took_queen", "hinglish", [], Random(1))
    assert line.text in commentary.LINES["maa"]["chess_took_queen"]["hinglish"]
