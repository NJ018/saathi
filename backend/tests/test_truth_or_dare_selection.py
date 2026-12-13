"""Which bank prompt comes next: unseen first, then the least recently shown, never twice in a match."""
from random import Random

from app.games.truth_or_dare import selection
from app.games.truth_or_dare.bank import Prompt


def prompt(number, category="funny_playful", text=None):
    return Prompt(f"aarav_truth_{number:03d}", "aarav", "truth", category, "hinglish",
                  text or f"Sawaal number {number} kya hai?", True, False)


POOL = [prompt(number, category) for number, category in
        enumerate(["funny_playful", "nostalgia_memories", "creative_challenges", "funny_playful",
                   "relationship_bonding", "hypothetical_situations"], start=1)]


def test_exposure_keeps_the_latest_showing_and_ignores_junk():
    states = [{"shown": [["a", 5], ["b", 9]]}, {"shown": [["a", 7], ["c", "soon"], "junk"]}, "not a state", {}]
    assert selection.exposure(states) == {"a": 7, "b": 9}


def test_unseen_prompts_come_first():
    seen = {item.id: 1 for item in POOL[:5]}
    for seed in range(20):
        assert selection.choose(POOL, seen, [], [], Random(seed)).id == POOL[5].id


def test_once_everything_is_seen_the_oldest_come_back():
    seen = {item.id: 100 - number for number, item in enumerate(POOL)}     # the last ones are oldest
    picks = {selection.choose(POOL, seen, [], [], Random(seed)).id for seed in range(50)}
    assert POOL[0].id not in picks and picks <= {item.id for item in POOL[1:]}


def test_nothing_is_repeated_within_a_match():
    used = [item.id for item in POOL[:5]]
    assert selection.choose(POOL, {}, used, [], Random(1)).id == POOL[5].id
    assert selection.choose(POOL, {}, [item.id for item in POOL], [], Random(1)) is None


def test_the_last_two_categories_are_avoided_when_possible():
    recent = [prompt(90, "nostalgia_memories"), prompt(91, "funny_playful")]
    picks = {selection.choose(POOL, {}, [], recent, Random(seed)).category for seed in range(50)}
    assert picks.isdisjoint({"nostalgia_memories", "funny_playful"})


def test_categories_repeat_rather_than_run_out():
    only_funny = [prompt(1), prompt(4)]
    assert selection.choose(only_funny, {}, [], [prompt(9)], Random(1)) is not None


def test_wording_close_to_a_recent_prompt_is_avoided():
    similar = prompt(7, "creative_challenges", "Tumhara favourite breakfast dish kaunsa hai, sach batao?")
    different = prompt(8, "hypothetical_situations", "Agar ek din invisible ho jao toh kya karoge?")
    recent = [prompt(9, "relationship_bonding", "Tumhara favourite breakfast dish kaunsa hai?")]
    for seed in range(20):
        assert selection.choose([similar, different], {}, [], recent, Random(seed)).id == different.id


def test_the_same_inputs_give_the_same_prompt():
    assert selection.choose(POOL, {}, [], [], Random(3)) == selection.choose(list(reversed(POOL)), {}, [], [], Random(3))
