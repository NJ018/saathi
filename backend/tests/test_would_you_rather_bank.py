"""Would You Rather's question bank and how the next question is chosen. Data only: no model."""
import json
from random import Random

import pytest

from app.games.would_you_rather import bank, selection


def record(**changes):
    base = {"id": "wyr_universal_0001", "persona": "universal", "category": "career_money", "language": "hinglish",
            "question": "Career mein tum kya choose karoge?", "option_a": "Zyada paise, kam free time",
            "option_b": "Kam paise, zyada waqt", "group_safe": True, "adults_only": False}
    return {**base, **changes}


def test_the_shipped_bank_loads_whole():
    loaded = bank.load()
    assert len(loaded.questions) == 2_000 and loaded.rejected == ()
    assert len({question.id for question in loaded.questions}) == 2_000
    personas = {question.persona for question in loaded.questions}
    assert personas == {"universal", "aarav", "meera", "arjun", "ananya", "papa", "maa", "kabir", "aditya", "kiara"}
    assert sum(question.persona == "universal" for question in loaded.questions) == 1_100
    assert {question.category for question in loaded.questions} == set(bank.CATEGORIES)


def test_the_shipped_bank_holds_questions_only():
    raw = json.loads(bank.PATH.read_text(encoding="utf-8"))
    assert all(set(item) == bank.FIELDS for item in raw), "no answers, choices, scores or reactions"
    # Bilingual since Phase 5B: the two options differ in each language a record is written in.
    for item in raw:
        a, b = item["option_a"], item["option_b"]
        pairs = [(a, b)] if isinstance(a, str) else [(a[language], b[language]) for language in ("en", "hinglish")]
        assert all(left.strip().casefold() != right.strip().casefold() for left, right in pairs), item["id"]


def test_partner_questions_are_adults_only_whatever_the_flag_says():
    loaded = bank.read([record(id="wyr_kiara_0001", persona="kiara", adults_only=False)])
    assert loaded.questions[0].adults_only


@pytest.mark.parametrize("changes, reason", [
    ({"persona": "nobody", "id": "wyr_nobody_0001"}, "unknown persona"),
    ({"category": "sports"}, "unknown category"),
    ({"language": "french"}, "unknown language"),
    ({"id": "wyr_aarav_0001"}, "id doesn't match wyr_persona_number"),
    ({"id": "universal_0001"}, "id doesn't match wyr_persona_number"),
    ({"question": "Kya?"}, "question length"),
    ({"option_a": "  "}, "option length"),
    ({"option_b": "zyada paise,  kam free time"}, "the two options are the same"),
    ({"group_safe": "yes"}, "group_safe and adults_only must be true or false"),
    ({"question": 7}, "a text field isn't text"),
    ({"selected_option": "A"}, "unknown field selected_option"),
])
def test_bad_records_are_left_out_never_repaired(changes, reason):
    bad = record(**changes)
    loaded = bank.read([bad, record(id="wyr_universal_0002", option_a="Ek", option_b="Do")])
    assert [question.id for question in loaded.questions] == ["wyr_universal_0002"]
    assert loaded.rejected == ((bad["id"], reason),)


def test_a_reversed_copy_is_a_duplicate_not_a_new_question():
    loaded = bank.read([record(), record(id="wyr_universal_0002", question="Ulta sawaal?",
                                         option_a="Kam paise, zyada waqt", option_b="Zyada  paise, kam free time"),
                        record(id="wyr_universal_0001", option_a="Ek", option_b="Do")])
    assert [question.id for question in loaded.questions] == ["wyr_universal_0001"]
    assert loaded.rejected == (("wyr_universal_0002", "duplicate"), ("wyr_universal_0001", "duplicate"))


def test_an_unreadable_file_gives_an_empty_bank(tmp_path):
    broken = tmp_path / "questions.json"
    broken.write_text("{nope", encoding="utf-8")
    assert bank.load_file(broken).questions == ()
    assert bank.load_file(tmp_path / "missing.json").rejected == (("file", "unreadable or not JSON"),)


# --- Eligibility --------------------------------------------------------------------------------

def test_a_table_gets_universal_questions_and_its_own_companions_only():
    pool = bank.load().eligible(["papa"], bank.MIXED, group=False, adult=True)
    assert {question.persona for question in pool} == {"universal", "papa"}


def test_a_group_table_only_gets_group_safe_questions():
    pool = bank.load().eligible(["papa", "maa"], bank.MIXED, group=True, adult=True)
    assert pool and all(question.group_safe for question in pool)


def test_minors_never_get_adults_only_questions():
    pool = bank.load().eligible(["aarav"], bank.MIXED, group=False, adult=False)
    assert pool and not any(question.adults_only for question in pool)


def test_surprise_me_never_includes_the_fictional_life_or_death_dilemmas():
    loaded = bank.load()
    mixed = loaded.eligible(["kabir"], bank.MIXED, group=False, adult=True)
    assert not any(question.category == "impossible_choices" for question in mixed)
    chosen = loaded.eligible(["kabir"], "impossible_choices", group=False, adult=True)
    assert chosen and all(question.category == "impossible_choices" for question in chosen)
    assert loaded.eligible(["kabir"], "impossible_choices", group=False, adult=False) == []
    assert loaded.eligible(["kabir", "papa"], "impossible_choices", group=True, adult=True) == []


def test_a_category_narrows_the_pool():
    pool = bank.load().eligible(["meera"], "travel_adventure", group=False, adult=True)
    assert pool and {question.category for question in pool} == {"travel_adventure"}


# --- Choosing -------------------------------------------------------------------------------------

def questions(count, category="career_money"):
    return [bank.Question(f"wyr_universal_{index:04d}", "universal", category, "hinglish", f"Sawaal number {index}?",
                          f"Pehla {index}", f"Doosra {index}", True, False) for index in range(count)]


def test_unseen_questions_come_first_and_none_repeats_in_a_match():
    pool = questions(4)
    seen = {pool[0].id: 10, pool[1].id: 20}
    picks = [selection.choose(pool, seen, [], [], Random(seed)).id for seed in range(30)]
    assert set(picks) == {pool[2].id, pool[3].id}
    assert selection.choose(pool, seen, [pool[2].id, pool[3].id], [], Random(1)).id in {pool[0].id, pool[1].id}
    assert selection.choose(pool, {}, [question.id for question in pool], [], Random(1)) is None


def test_once_everything_is_seen_the_least_recent_comes_back():
    pool = questions(8)
    seen = {question.id: 100 + index for index, question in enumerate(pool)}
    picks = {selection.choose(pool, seen, [], [], Random(seed)).id for seed in range(40)}
    assert picks <= {question.id for question in pool[:selection.choose.__globals__["RECYCLE_FROM"]]}


def test_history_comes_from_saved_matches_and_ignores_junk():
    states = [{"shown": [["wyr_universal_0001", 5], ["wyr_universal_0002", 9]]},
              {"shown": [["wyr_universal_0001", 7], "junk", [3, 4]]}, "not a state"]
    assert selection.exposure(states) == {"wyr_universal_0001": 7, "wyr_universal_0002": 9}
