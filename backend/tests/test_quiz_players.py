"""How companions answer quiz questions: fair strengths, believable timing, no peeking, and hurrying."""
from random import Random
from statistics import mean

import pytest

from app.games.quiz import players
from app.personas.registry import CHARACTERS

SHOWN, WINDOW = 1_000_000, 30_000
DEADLINE = SHOWN + WINDOW
CATEGORIES = ("movie", "movie-clue", "object-guess", "nostalgia", "brain-teasers")


def plans(character="meera", category="movie", count=4000, text="A short question?", options="abcd", seed=0):
    rng = Random(seed)
    return [players.plan(character, category, text, list(options), "b", SHOWN, DEADLINE, rng) for _ in range(count)]


def test_every_companion_has_a_pace_and_small_balanced_strengths():
    assert set(players.PLAYERS) == set(CHARACTERS)
    for key, player in players.PLAYERS.items():
        assert player.pace in players.PACES
        assert set(player.strengths) <= set(CATEGORIES)
        assert all(abs(value) <= 0.05 for value in player.strengths.values()), key
        assert abs(sum(player.strengths.values())) <= 0.02, key
    assert len({player.pace for player in players.PLAYERS.values()}) == 3
    assert players.player("unknown") == players.DEFAULT


def test_the_chance_of_being_right_stays_believable():
    for key in CHARACTERS:
        for category in CATEGORIES:
            four, two = players.chance(key, category, 4), players.chance(key, category, 2)
            assert 0.55 <= four <= 0.75 and two > four, (key, category)


def test_companions_are_right_about_as_often_as_their_chance():
    drawn = plans("aarav", "object-guess")
    right = sum(plan["option"] == "b" for plan in drawn) / len(drawn)
    expected = players.chance("aarav", "object-guess", 4) * (1 - players.TIME_OUT)
    assert abs(right - expected) < 0.03


def test_answers_land_inside_the_window_and_rarely_run_out_of_time():
    drawn = plans()
    timed_out = [plan for plan in drawn if plan["option"] is None]
    assert all(plan["at"] == DEADLINE for plan in timed_out)
    assert len(timed_out) / len(drawn) < 0.06
    for plan in drawn:
        if plan["option"] is not None:
            assert SHOWN + players.FASTEST_MS <= plan["at"] <= DEADLINE - players.MARGIN_MS


def test_speed_says_nothing_about_being_right():
    drawn = [plan for plan in plans(count=6000) if plan["option"]]
    right = mean(plan["at"] for plan in drawn if plan["option"] == "b")
    wrong = mean(plan["at"] for plan in drawn if plan["option"] != "b")
    assert abs(right - wrong) < 600


def test_paces_differ_and_long_questions_take_longer():
    quick = mean(plan["at"] for plan in plans("aarav") if plan["option"])
    deliberate = mean(plan["at"] for plan in plans("papa") if plan["option"])
    longer = mean(plan["at"] for plan in plans("aarav", text="x" * 400) if plan["option"])
    assert quick + 3000 < deliberate and quick + 3000 < longer


def test_a_wrong_answer_is_one_of_the_other_choices():
    assert {plan["option"] for plan in plans(options="ab")} <= {"a", "b", None}
    assert {plan["option"] for plan in plans()} == {"a", "b", "c", "d", None}


def test_the_same_seed_plans_the_same_answers():
    assert plans(count=50, seed=9) == plans(count=50, seed=9)


def test_once_the_user_answers_everyone_still_thinking_locks_in_soon():
    now = SHOWN + 5000
    before = [None, {"option": "a", "at": SHOWN + 4000}, {"option": "c", "at": SHOWN + 25_000},
              {"option": None, "at": DEADLINE}]
    after = players.hurry(before, now, Random(1))
    assert after[0] is None and after[1] == before[1], "already locked in"
    assert now < after[2]["at"] <= now + 2000 and after[2]["option"] == "c"
    assert now < after[3]["at"] < DEADLINE and after[3]["option"] is None, "a timeout becomes a pass"
    assert after[2]["at"] < after[3]["at"], "one after another"


@pytest.mark.parametrize("character", list(CHARACTERS))
def test_hurrying_never_makes_a_planned_answer_later(character):
    rng = Random(4)
    for plan in plans(character, count=200):
        hurried = players.hurry([None, plan], SHOWN + 3000, rng)[1]
        assert hurried["at"] <= max(plan["at"], SHOWN + 3000 + 2000) and hurried["option"] == plan["option"]
