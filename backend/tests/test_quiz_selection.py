"""Which questions a new quiz asks: history, the shuffle bag, Surprise Me, topics and near-duplicates."""
import json
from collections import Counter
from random import Random

import pytest

from app.games.quiz.bank import CATEGORIES, default_bank, load
from app.games.quiz.selection import MIXED, NotEnoughQuestions, Seen, available, capacity, history, pick, quotas


def small_bank(tmp_path, per_category=12, extra=None):
    """`per_category` unrelated questions in every category, plus `extra` records by category."""
    files = {}
    for category in CATEGORIES:
        rows = [{"question": f"{category} puzzle {number}: which word is {category}{number}?",
                 "category": category, "answer": f"{category}{number}",
                 "choices": [f"{category}{number}", "alpha", "beta", "gamma"]}
                for number in range(per_category)]
        files[category] = rows + (extra or {}).get(category, [])
    for category, rows in files.items():
        (tmp_path / f"{category}.json").write_text(json.dumps(rows), encoding="utf-8")
    return load(tmp_path, tmp_path / "no-review.json")


def played(questions, start=0, shown=None):
    """A saved match's state after showing the first `shown` of `questions` (all by default)."""
    shown = len(questions) if shown is None else shown
    return {"questions": [{"id": question.id, "shown_at": start + number if number < shown else None}
                          for number, question in enumerate(questions)]}


# --- History ----------------------------------------------------------------------------------

def test_shown_questions_are_seen_and_unshown_ones_held_only_by_unfinished_matches():
    state = {"questions": [{"id": "qa", "shown_at": 5}, {"id": "qb", "shown_at": None}]}
    later = {"questions": [{"id": "qa", "shown_at": 9}, {"id": "qc", "shown_at": None}]}
    seen, held = history([("completed", state), ("paused", later)])
    assert seen == {"qa": Seen(2, 9)} and held == {"qc"}
    for status in ("active", "paused"):
        assert history([(status, state)])[1] == {"qb"}
    for status in ("completed", "abandoned"):
        assert history([(status, state)]) == ({"qa": Seen(1, 5)}, set())


# --- The shuffle bag --------------------------------------------------------------------------

def test_unseen_questions_come_first_then_the_longest_ago(tmp_path):
    bank = small_bank(tmp_path)
    matches, asked = [], []
    for number in range(3):
        seen, held = history(matches)
        questions = pick(bank, "movie", 5, seen, held, Random(number))
        asked.append({question.id for question in questions})
        matches.append(("completed", played(questions, start=1000 * number)))
    assert not asked[0] & asked[1], "ten questions before any repeat"
    unseen = {question.id for question in bank.questions if question.category == "movie"} - asked[0] - asked[1]
    assert unseen < asked[2] and len(asked[2] & asked[0]) == 3 and not asked[2] & asked[1]


def test_a_real_category_is_used_up_before_anything_repeats():
    bank = default_bank()
    size = capacity(bank, "nostalgia", set())
    matches, order = [], []
    while len(order) + 20 <= size:
        seen, held = history(matches)
        questions = pick(bank, "nostalgia", 20, seen, held, Random(len(order)))
        order += [question.id for question in questions]
        matches.append(("completed", played(questions, start=len(order) * 100)))
    groups = [bank.by_id[qid].group for qid in order]
    assert len(set(groups)) == len(groups) and len(order) >= size - 19


def test_after_a_full_cycle_the_least_seen_come_back_first(tmp_path):
    bank = small_bank(tmp_path, per_category=6)
    movie = [question for question in bank.questions if question.category == "movie"]
    twice = played(movie[:3], start=0)
    once = played(movie, start=100)
    seen, held = history([("completed", twice), ("completed", once)])
    chosen = pick(bank, "movie", 3, seen, held, Random(1))
    assert {question.id for question in chosen} == {question.id for question in movie[3:]}


def test_questions_held_by_a_saved_match_are_skipped(tmp_path):
    bank = small_bank(tmp_path)
    movie = [question for question in bank.questions if question.category == "movie"]
    saved = played(movie[:8], shown=2)
    seen, held = history([("paused", saved)])
    chosen = pick(bank, "movie", 4, seen, held, Random(3))
    assert not {question.id for question in chosen} & {question.id for question in movie[2:8]}
    assert capacity(bank, "movie", held) == 6
    with pytest.raises(NotEnoughQuestions) as refused:
        pick(bank, "movie", 7, seen, held, Random(3))
    assert refused.value.available == 6


def test_picking_is_repeatable_with_the_same_seed(tmp_path):
    bank = small_bank(tmp_path)
    first = [question.id for question in pick(bank, MIXED, 10, {}, set(), Random(42))]
    assert first == [question.id for question in pick(bank, MIXED, 10, {}, set(), Random(42))]
    assert first != [question.id for question in pick(bank, MIXED, 10, {}, set(), Random(43))]


def test_unknown_categories_are_refused(tmp_path):
    with pytest.raises(ValueError):
        pick(small_bank(tmp_path), "sports", 5, {}, set(), Random(0))


# --- Surprise Me --------------------------------------------------------------------------------

@pytest.mark.parametrize("length", [5, 10, 20])
def test_surprise_me_shares_questions_evenly_between_categories(length):
    for seed in range(5):
        counts = Counter(question.category for question in pick(default_bank(), MIXED, length, {}, set(), Random(seed)))
        assert set(counts) == set(CATEGORIES) and max(counts.values()) - min(counts.values()) <= 1, counts


def test_the_extra_questions_go_to_different_categories_each_time():
    extras = {category for seed in range(30)
              for category, count in quotas(sorted(CATEGORIES), 7, Random(seed)).items() if count == 2}
    assert extras == set(CATEGORIES)


def test_surprise_me_prefers_an_unseen_question_to_an_even_share(tmp_path):
    bank = small_bank(tmp_path, per_category=4)
    movie = [question for question in bank.questions if question.category == "movie"]
    seen, held = history([("completed", played(movie))])
    chosen = pick(bank, MIXED, 16, seen, held, Random(2))
    assert not any(question.category == "movie" for question in chosen)


def test_surprise_me_avoids_the_same_category_twice_in_a_row():
    for seed in range(10):
        chosen = pick(default_bank(), MIXED, 20, {}, set(), Random(seed))
        assert all(first.category != second.category for first, second in zip(chosen, chosen[1:]))


# --- Topics and near-duplicates -----------------------------------------------------------------

def sholay(text):
    return {"question": text, "category": "movie", "answer": "Sholay", "choices": ["Sholay", "Deewar", "Don", "Zanjeer"]}


def test_two_questions_about_the_same_film_are_kept_apart(tmp_path):
    bank = small_bank(tmp_path, per_category=0, extra={"movie": [
        sholay("Which film had a villain named Gabbar Singh?"),
        sholay("Which 1975 film was set in the village of Ramgarh?"),
        {"question": "Which film featured the line about mother on your side?", "category": "movie",
         "answer": "Deewar", "choices": ["Sholay", "Deewar", "Don", "Zanjeer"]}]})
    for seed in range(20):
        chosen = pick(bank, "movie", 2, {}, set(), Random(seed))
        assert {question.topic for question in chosen} == {"sholay", "deewar"}


def test_near_duplicates_never_meet_in_one_match(tmp_path):
    bank = small_bank(tmp_path, per_category=0, extra={"movie": [
        sholay("In which film does Gabbar Singh ask how many men there were?"),
        sholay("In which film does Gabbar Singh ask how many men were there?"),
        {"question": "Which film starred a lawyer named Vijay?", "category": "movie", "answer": "Deewar",
         "choices": ["Sholay", "Deewar", "Don", "Zanjeer"]}]})
    assert capacity(bank, "movie", set()) == 2
    for seed in range(10):
        groups = [question.group for question in pick(bank, "movie", 2, {}, set(), Random(seed))]
        assert len(set(groups)) == 2
    with pytest.raises(NotEnoughQuestions):
        pick(bank, "movie", 3, {}, set(), Random(0))


def test_holding_one_near_duplicate_holds_its_twin(tmp_path):
    bank = small_bank(tmp_path, per_category=0, extra={"movie": [
        sholay("In which film does Gabbar Singh ask how many men there were?"),
        sholay("In which film does Gabbar Singh ask how many men were there?")]})
    first = bank.questions[0]
    assert available(bank, "movie", {first.id}) == []
