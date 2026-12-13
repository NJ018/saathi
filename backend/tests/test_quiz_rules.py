"""Quiz Battle rules: setup, shuffling, deadlines, answering, closing, scoring, results and the view."""
import json
from collections import Counter
from random import Random

import pytest

from app.games.base import IllegalMove
from app.games.quiz import rules
from app.games.quiz.bank import Question, default_bank, question_id

NOW = 1_800_000_000_000
TEXT = "Which planet is known as the red planet?"


def question(text=TEXT, answer="Mars", choices=("Mars", "Venus", "Jupiter", "Saturn"), category="movie", last=()):
    qid = question_id(category, text)
    return Question(qid, category, text, answer, tuple(choices), group=qid, topic=None, last=tuple(last))


def fresh(count=3, companions=("aarav",), seed=1):
    return rules.new_state([question(f"{TEXT} ({number})") for number in range(count)], "movie", list(companions),
                           "btest", Random(seed))


def opened(state=None, now=NOW, plans=None):
    """Show the next question; `plans` replaces the companions' planned answers."""
    state = rules.show_next(state or fresh(), now, Random(2))
    if plans is not None:
        item = rules.current(state)
        item["plans"] = [None, *plans]
    return state


def letter(state, correct=True):
    item = rules.current(state)
    return item["answer"] if correct else next(option["id"] for option in item["options"] if option["id"] != item["answer"])


def keys(value):
    """Every dictionary key anywhere inside `value`."""
    if isinstance(value, dict):
        return set(value) | {key for item in value.values() for key in keys(item)}
    if isinstance(value, list):
        return {key for item in value for key in keys(item)}
    return set()


# --- Setup --------------------------------------------------------------------------------------

def test_time_allowed_grows_with_length_within_bounds():
    assert rules.seconds_for("Short?") == 30
    assert rules.seconds_for("x" * 300) == 40
    assert rules.seconds_for("x" * 5000) == 45
    lengths = [rules.seconds_for("x" * size) for size in range(0, 600, 20)]
    assert lengths == sorted(lengths) and set(lengths) <= {30, 35, 40, 45}


def test_every_real_question_gets_between_thirty_and_forty_five_seconds():
    assert {rules.seconds_for(item.text) for item in default_bank().questions} <= {30, 35, 40, 45}


def test_choices_are_shuffled_but_the_answer_follows_its_text():
    item = question()
    positions = Counter()
    for seed in range(400):
        options, answer = rules.shuffled(item, Random(seed))
        assert [option["id"] for option in options] == list("abcd")
        assert next(option["text"] for option in options if option["id"] == answer) == "Mars"
        positions[answer] += 1
    assert set(positions) == set("abcd") and min(positions.values()) > 60


def test_choices_about_the_whole_set_stay_last():
    item = question(answer="None of these", choices=("Pluto", "None of these", "Ceres", "Eris"), last=("None of these",))
    for seed in range(50):
        options, answer = rules.shuffled(item, Random(seed))
        assert options[-1]["text"] == "None of these" and answer == "d"


def test_two_choice_questions_use_two_letters():
    options, answer = rules.shuffled(question(answer="True", choices=("True", "False")), Random(0))
    assert [option["id"] for option in options] == ["a", "b"] and answer in "ab"


def test_a_new_match_waits_for_the_first_question():
    state = fresh(companions=("aarav", "maa"))
    assert rules.validate(state) is state
    assert (state["phase"], state["index"], state["players"], state["bank"]) == ("ready", -1, [None, "aarav", "maa"], "btest")
    assert all(item["shown_at"] is None and item["answers"] == [None] * 3 for item in state["questions"])
    assert state["scores"][0] == rules.score() and len(state["scores"]) == 3
    json.dumps(state)


@pytest.mark.parametrize("change", [{"schema": 9}, {"phase": "thinking"}, {"players": ["aarav", None]},
                                   {"length": 4}, {"index": 7}, {"scores": []}, {"players": [None]}])
def test_damaged_states_are_refused(change):
    with pytest.raises(IllegalMove) as refused:
        rules.validate({**fresh(), **change})
    assert refused.value.code == "invalid_state"


# --- Showing and answering ------------------------------------------------------------------

def test_showing_a_question_starts_its_clock_and_plans_the_companions():
    state = opened()
    item = rules.current(state)
    assert (state["phase"], state["index"]) == ("question", 0)
    assert item["shown_at"] == NOW and item["deadline"] == NOW + item["seconds"] * 1000
    assert item["plans"][0] is None and NOW < item["plans"][1]["at"] <= item["deadline"]
    with pytest.raises(IllegalMove) as refused:
        rules.show_next(state, NOW, Random(0))
    assert refused.value.code == "question_open"


def test_an_answer_is_locked_once():
    state = opened()
    answered = rules.answer(state, 0, "b", NOW + 4000, Random(0))
    assert rules.current(answered)["answers"][0] == {"option": "b", "at": NOW + 4000}
    assert rules.current(state)["answers"][0] is None, "the earlier state is left alone"
    with pytest.raises(IllegalMove) as twice:
        rules.answer(answered, 0, "a", NOW + 5000, Random(0))
    assert twice.value.code == "already_answered"


def test_only_the_choices_shown_can_be_answered():
    state = opened(rules.new_state([question(answer="True", choices=("True", "False"))], "movie", ["aarav"], "b",
                                   Random(0)))
    with pytest.raises(IllegalMove) as refused:
        rules.answer(state, 0, "c", NOW + 1000, Random(0))
    assert refused.value.code == "invalid_option"


def test_answers_are_taken_until_a_second_after_the_deadline():
    state = opened()
    deadline = rules.current(state)["deadline"]
    late = rules.answer(state, 0, "a", deadline + rules.GRACE_MS, Random(0))
    assert rules.current(late)["answers"][0]["at"] == deadline
    with pytest.raises(IllegalMove) as refused:
        rules.answer(state, 0, "a", deadline + rules.GRACE_MS + 1, Random(0))
    assert refused.value.code == "question_closed"
    with pytest.raises(IllegalMove) as ready:
        rules.answer(fresh(), 0, "a", NOW, Random(0))
    assert ready.value.code == "question_closed"


def test_companions_still_thinking_hurry_once_the_user_answers():
    state = opened(plans=[{"option": "a", "at": NOW + 20_000}])
    answered = rules.answer(state, 0, "a", NOW + 3000, Random(0))
    assert NOW + 3000 < rules.current(answered)["plans"][1]["at"] <= NOW + 3000 + 2000


# --- Closing --------------------------------------------------------------------------------

def test_a_question_closes_when_everyone_has_answered_or_time_is_up():
    state = opened(plans=[{"option": "a", "at": NOW + 5000}])
    deadline = rules.current(state)["deadline"]
    assert not rules.due(state, NOW + 4999)
    assert not rules.due(state, NOW + 6000), "the user hasn't answered"
    assert not rules.due(state, deadline + rules.GRACE_MS - 1), "a last-second answer may be on its way"
    assert rules.due(state, deadline + rules.GRACE_MS)
    answered = rules.answer(state, 0, "a", NOW + 6000, Random(0))
    assert rules.due(answered, NOW + 6000), "the companion locked in earlier"
    waiting = rules.answer(opened(plans=[{"option": "a", "at": NOW + 9000}]), 0, "a", NOW + 6000, Random(0))
    assert not rules.due(waiting, NOW + 6000) and rules.due(waiting, deadline)


def test_closing_scores_everyone_the_same_way():
    state = opened(fresh(companions=("aarav", "maa", "papa")), plans=[
        {"option": None, "at": NOW + 1}, {"option": None, "at": NOW + 1}, {"option": None, "at": NOW + 1}])
    item = rules.current(state)
    right, wrong = letter(state), letter(state, correct=False)
    item["plans"] = [None, {"option": right, "at": NOW + 3000}, {"option": wrong, "at": NOW + 4000},
                     {"option": right, "at": item["deadline"]}]
    state = rules.answer(state, 0, right, NOW + 2000, Random(0))
    rules.current(state)["plans"][3] = {"option": right, "at": item["deadline"]}   # planned to run out of time
    closed, facts = rules.close(state, item["deadline"])
    scores = closed["scores"]
    assert [tally["points"] for tally in scores] == [100, 100, 0, 0]
    assert [(tally["right"], tally["wrong"], tally["missed"]) for tally in scores] == [(1, 0, 0), (1, 0, 0), (0, 1, 0),
                                                                                         (0, 0, 1)]
    assert (facts["right"], facts["wrong"], facts["missed"]) == ([0, 1], [2], [3])
    assert scores[0]["time_ms"] == 2000 and scores[1]["time_ms"] == 3000
    assert closed["phase"] == "reveal" and rules.current(closed)["closed_at"] == item["deadline"]


def test_a_companion_answer_planned_after_the_close_does_not_count():
    state = opened(plans=[{"option": "a", "at": NOW + 9000}])
    state = rules.answer(state, 0, "a", NOW + 1000, Random(0))
    rules.current(state)["plans"][1] = {"option": letter(state), "at": NOW + 9000}
    closed, facts = rules.close(state, NOW + 5000)
    assert facts["missed"] == [1] and rules.current(closed)["answers"][1] is None


def test_streaks_best_runs_and_the_deficit_are_kept():
    state = fresh(count=4)
    for number, (mine, theirs) in enumerate([(False, True), (False, True), (True, False), (True, False)]):
        state = opened(state, now=NOW + number * 60_000)
        item = rules.current(state)
        item["plans"] = [None, {"option": letter(state, theirs), "at": item["shown_at"] + 1000}]
        state = rules.answer(state, 0, letter(state, mine), item["shown_at"] + 2000, Random(0))
        state, facts = rules.close(state, item["shown_at"] + 2000)
    assert state["behind"] == 200 and facts["was_behind"] == 200 and facts["last"]
    assert (state["scores"][0]["streak"], state["scores"][0]["best"], state["scores"][1]["best"]) == (2, 2, 2)
    assert state["phase"] == "over" and facts["after"] == [0, 1]


# --- Results ----------------------------------------------------------------------------------

def finished(points):
    state = fresh(count=1, companions=["aarav", "maa", "papa"][:len(points) - 1])
    state = {**state, "phase": "over", "index": 0,
             "scores": [{**rules.score(), "points": value, "right": value // 100} for value in points]}
    return state


@pytest.mark.parametrize("points, result, winner, places", [
    ([300, 200], "win", 0, [1, 2]),
    ([200, 300], "loss", 1, [2, 1]),
    ([300, 300], "draw", None, [1, 1]),
    ([100, 300, 300], "loss", None, [3, 1, 1]),
    ([300, 300, 100, 0], "draw", None, [1, 1, 3, 4]),
    ([0, 0, 0, 0], "draw", None, [1, 1, 1, 1]),
])
def test_the_highest_score_wins_and_equal_scores_share_a_place(points, result, winner, places):
    state = finished(points)
    assert rules.result(state) == result and rules.outcome(state).winner == winner
    assert rules.outcome(state).finished and [row["rank"] for row in rules.standings(state)] == places


def test_an_unfinished_match_has_no_winner_yet():
    assert rules.outcome(fresh()).finished is False


# --- What players see -------------------------------------------------------------------------

def test_an_open_question_never_shows_its_answer_or_anyone_elses_choice():
    state = opened(fresh(companions=("aarav", "maa")), plans=[{"option": "a", "at": NOW + 3000},
                                                               {"option": "b", "at": NOW + 20_000}])
    state = rules.answer(state, 0, "c", NOW + 4000, Random(0))
    view = rules.view(state, NOW + 4000)
    assert not keys(view) & {"answer", "answers", "plans", "option"}
    assert view["reveal"] is None and view["review"] is None and view["my_answer"] == "c"
    assert set(view["question"]) == {"category", "category_name", "text", "options", "seconds"}
    assert view["locked"] == [True, True, False] and view["deadline_in_ms"] == rules.current(state)["deadline"] - NOW - 4000
    assert 0 < view["refresh_in_ms"] <= 3000, "ask again when the next companion locks in"
    json.dumps(view)


def test_the_view_counts_down_to_the_close_including_the_grace_second():
    state = opened(plans=[{"option": None, "at": NOW + 30_000}])
    deadline = rules.current(state)["deadline"]
    view = rules.view(state, deadline - 1000)
    assert view["deadline_in_ms"] == 1000 and view["refresh_in_ms"] == 1000 + rules.GRACE_MS


def test_the_reveal_shows_the_answer_and_every_choice():
    state = opened(plans=[{"option": "a", "at": NOW + 1000}])
    state = rules.answer(state, 0, letter(state), NOW + 2000, Random(0))
    closed, _ = rules.close(state, NOW + 2000)
    view = rules.view(closed, NOW + 2500)
    assert view["reveal"]["answer"] == letter(state)
    assert [(row["seat"], row["option"], row["ms"]) for row in view["reveal"]["answers"]] == [
        (0, letter(state), 2000), (1, "a", 1000)]
    assert view["reveal"]["answers"][0]["correct"] and view["reveal"]["answers"][0]["points"] == 100


def test_the_review_lists_only_questions_that_were_shown():
    state = fresh(count=2)
    for number in range(2):
        state = opened(state, now=NOW + number * 60_000, plans=[{"option": "a", "at": NOW + number * 60_000 + 1000}])
        state = rules.answer(state, 0, "a", NOW + number * 60_000 + 2000, Random(0))
        state, _ = rules.close(state, NOW + number * 60_000 + 2000)
    review = rules.view(state, None)["review"]
    assert [row["number"] for row in review] == [1, 2] and all("answer" in row for row in review)


def test_a_list_shows_progress_but_no_questions():
    preview = rules.preview(opened())
    assert preview == {"category": "movie", "category_name": "Movie Trivia", "length": 3, "number": 1,
                       "phase": "question", "points": [0, 0]}
