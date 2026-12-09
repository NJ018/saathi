"""Companion playing styles and reactions: coverage, languages, event matching, repetition."""
import re
from random import Random

import pytest

from app.games.base import Played
from app.games.personalities import PERSONALITIES, personality
from app.games.reactions import EVENTS, LANGUAGES, LINES, MAJOR, choose_line, move_event, react
from app.games.tictactoe import STYLES
from app.personas.registry import CHARACTERS

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
# Every user-facing game moment the brief asks for, plus both kinds of block.
IMPORTANT = ("match_started", "companion_block", "companion_threat", "companion_won", "human_won", "draw")


def played(seat, *facts):
    return Played(state={}, move=0, seat=seat, facts=frozenset(facts))


def test_every_character_has_a_known_playing_style():
    assert set(PERSONALITIES) == set(CHARACTERS)
    for key, item in PERSONALITIES.items():
        assert item.style in STYLES and item.traits
    assert personality("unknown").style == "balanced"
    # Styles vary across the cast rather than following a single pattern.
    assert len({item.style for item in PERSONALITIES.values()}) >= 4


@pytest.mark.parametrize("character", list(CHARACTERS))
def test_every_character_reacts_to_every_event_in_every_language(character):
    assert set(LINES[character]) == set(EVENTS)
    for event in EVENTS:
        for language in LANGUAGES:
            options = LINES[character][event][language]
            assert options and all(line.strip() for line in options)
            assert len(options) >= (2 if event in IMPORTANT else 1), (event, language)
            assert len(set(options)) == len(options)
            for line in options:
                assert len(line) <= 120, line
                if language == "hindi":
                    assert DEVANAGARI.search(line), line
                else:
                    assert not DEVANAGARI.search(line), line


def test_lines_differ_between_characters():
    for event in ("companion_won", "human_won", "draw"):
        english = [LINES[key][event]["english"] for key in CHARACTERS]
        assert len({options for options in english}) == len(english)


def test_lines_stay_kind_when_the_user_loses():
    unkind = re.compile(r"\b(?:loser|stupid|idiot|pathetic|useless|bad at|terrible|you always lose)\b", re.I)
    for character in LINES.values():
        for options in character["companion_won"].values():
            assert not any(unkind.search(line) for line in options)


def test_events_come_only_from_proven_facts():
    assert move_event(played(0, "first_move", "opening"), played(1, "first_move"), None, False) == "human_first_move"
    assert move_event(None, played(1, "opening", "first_move"), None, False) == "companion_first_move"
    assert move_event(played(0), played(1, "first_move"), None, False) is None
    assert move_event(played(0, "threat"), played(1, "blocked"), None, False) == "companion_block"
    assert move_event(played(0, "threat", "fork"), played(1, "blocked"), None, False) == "interesting_move"
    assert move_event(played(0), played(1, "threat"), None, False) == "companion_threat"
    assert move_event(played(0, "blocked"), played(1), None, False) == "human_block"
    assert move_event(played(0, "blocked"), played(1, "threat"), None, False) == "companion_threat"
    assert move_event(played(0, "win"), None, "human", True) == "human_won"
    assert move_event(played(0), played(1, "win", "blocked"), "companion", True) == "companion_won"
    assert move_event(played(0, "draw"), None, None, True) == "draw"
    assert move_event(played(0), played(1), None, False) is None


def test_lines_follow_the_language_preference():
    rng = Random(0)
    assert DEVANAGARI.search(choose_line("maa", "draw", "hindi", [], rng).text)
    hinglish = choose_line("aarav", "companion_won", "hinglish", [], rng)
    assert hinglish.language == "hinglish" and hinglish.text in LINES["aarav"]["companion_won"]["hinglish"]
    assert choose_line("kabir", "draw", None, [], rng).language == "english"
    assert choose_line("kabir", "draw", "french", [], rng).language == "english"
    assert choose_line("nobody", "draw", "english", [], rng) is None


def test_recent_lines_are_avoided_and_the_oldest_is_reused_first():
    options = LINES["meera"]["companion_block"]["english"]
    ids = [f"meera.companion_block.english.{index}" for index in range(len(options))]
    for seed in range(10):
        assert choose_line("meera", "companion_block", "english", [ids[0]], Random(seed)).line_id == ids[1]
    assert choose_line("meera", "companion_block", "english", [ids[1], ids[0]], Random(0)).line_id == ids[1]


def test_repeated_matches_rotate_through_the_start_lines():
    commentary, seen = {}, []
    for version in range(1, 5):
        reaction, commentary = react("arjun", "match_started", "english", {"recent": commentary.get("recent", [])},
                                     version, Random(version))
        seen.append(reaction.text)
    assert seen[0] != seen[1] and seen[1] != seen[2]


def test_minor_events_wait_a_move_but_major_ones_do_not():
    reaction, commentary = react("papa", "match_started", "english", {}, 1, Random(0))
    assert reaction.event == "match_started" and commentary["last"]["version"] == 1
    skipped, after = react("papa", "human_first_move", "english", commentary, 2, Random(0))
    assert skipped is None and after["last"]["version"] == 1
    shown, later = react("papa", "companion_threat", "english", after, 3, Random(0))
    assert shown.event == "companion_threat"
    blocked, _ = react("papa", "companion_block", "english", later, 4, Random(0))
    assert blocked.event == "companion_block"
    assert {"companion_won", "human_won", "draw", "abandoned"} <= MAJOR
    nothing, unchanged = react("papa", None, "english", later, 5, Random(0))
    assert nothing is None and unchanged["last"] == later["last"]


def test_recent_history_is_bounded():
    commentary = {}
    for version in range(1, 40):
        _, commentary = react("kiara", "match_started", "english", commentary, version * 2, Random(version))
    assert len(commentary["recent"]) <= 12
