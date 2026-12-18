"""Quiz Battle's question bank: the real files, stable IDs, checks, duplicates, review and versions."""
import json

import pytest

from app.games import localized
from app.games.quiz.bank import (CATEGORIES, QUESTION_DIR, REVIEW_FILE, default_bank, load, normalize,
                                 question_id)

CHOICES = ["Paris", "Rome", "Oslo", "Lima"]


def record(text, answer="Paris", choices=CHOICES, category="movie"):
    return {"question": text, "category": category, "answer": answer, "choices": list(choices)}


def bank_from(tmp_path, files, review=None):
    """A bank read from `files` (category -> list of records) in a fresh folder."""
    for category in CATEGORIES:
        (tmp_path / f"{category}.json").write_text(json.dumps(files.get(category, [])), encoding="utf-8")
    path = tmp_path / "review.json"
    path.write_text(json.dumps({"exclude": review or []}), encoding="utf-8")
    return load(tmp_path, path)


def codes(bank):
    return [(problem.file, problem.index, problem.code) for problem in bank.problems]


# --- The real banks ---------------------------------------------------------------------------

def test_every_record_in_the_real_banks_is_played_or_explained():
    bank = default_bank()
    raw = {category: json.loads((QUESTION_DIR / f"{category}.json").read_text(encoding="utf-8"))
           for category in CATEGORIES}
    assert bank.read == sum(len(rows) for rows in raw.values())
    assert len(bank.questions) + len(bank.problems) == bank.read
    # The files are well formed; only repeats and reviewed questions are left out.
    assert {problem.code for problem in bank.problems} <= {"duplicate", "excluded_in_review"}
    for category in CATEGORIES:
        playable = [question for question in bank.questions if question.category == category]
        assert len({question.group for question in playable}) >= 150, category


def test_every_playable_question_is_sound():
    for question in default_bank().questions:
        assert question.text.strip() and question.category in CATEGORIES
        assert len(question.choices) in (2, 4) and question.choices.count(question.answer) == 1
        assert len({normalize(choice) for choice in question.choices}) == len(question.choices)
        assert question.id == question_id(question.category, question.text)
        assert set(question.last) <= set(question.choices)


def test_review_entries_point_at_the_questions_they_name():
    review = json.loads(REVIEW_FILE.read_text(encoding="utf-8"))
    bank = default_bank()
    excluded = {problem.question for problem in bank.problems if problem.code == "excluded_in_review"}
    assert review["reviewed"] and review["scope"]
    for entry in review["exclude"]:
        rows = json.loads((QUESTION_DIR / entry["file"]).read_text(encoding="utf-8"))
        row = rows[entry["index"]]
        # Bilingual since Phase 5D: the ID is that of the wording the record was written in.
        original = row["question"][localized.key(row["language"])]
        assert question_id(row["category"], original) == row["id"] == entry["id"], entry["index"]
        assert entry["reason"].strip() and entry["id"] in excluded and entry["id"] not in bank.by_id
    assert excluded == {entry["id"] for entry in review["exclude"]}


def test_problems_name_positions_never_text():
    for problem in default_bank().problems:
        assert set(problem.__dict__) == {"file", "index", "code", "question"}
        assert not problem.question or problem.question.startswith("q")


def test_the_bank_is_read_once_per_process():
    assert default_bank() is default_bank()


# --- Identities -------------------------------------------------------------------------------

def test_ids_ignore_case_spacing_quotes_and_sentence_punctuation():
    same = question_id("movie", "Who directed ‘Sholay’?")
    assert question_id("movie", "  who   directed 'SHOLAY' ") == same
    assert question_id("movie", "Who directed Sholay.") == same
    assert same.startswith("q") and len(same) == 17
    assert question_id("movie-clue", "Who directed ‘Sholay’?") != same
    assert question_id("movie", "Who did not direct Sholay?") != same


def test_normalizing_keeps_numbers_signs_and_words_that_change_meaning():
    assert normalize("What is 3.5 + 1.5?") == "what is 3.5 + 1.5"
    assert normalize("Is 5-3 more than -1?") == "is 5-3 more than -1"
    assert normalize("A well-known co-star") == "a well known co star"
    assert normalize("Ｆｕｌｌ width") == "full width"


# --- Checks -----------------------------------------------------------------------------------

def test_bad_records_are_listed_and_good_ones_still_load(tmp_path):
    bank = bank_from(tmp_path, {"movie": [
        "not a record",
        record("Unknown category?", category="sports"),
        record("Wrong file?", category="nostalgia"),
        record("   "),
        record("Three choices?", choices=["Paris", "Rome", "Oslo"]),
        record("Same choice twice?", choices=["Paris", "paris", "Oslo", "Lima"]),
        record("Answer missing?", answer="Delhi"),
        record("Shuffle-proof?", answer="Both A and B", choices=["Paris", "Rome", "Both A and B", "Lima"]),
        record("A good question?"),
    ]})
    assert codes(bank) == [("movie.json", 0, "not_an_object"), ("movie.json", 1, "unknown_category"),
                           ("movie.json", 2, "category_mismatch"), ("movie.json", 3, "empty_text"),
                           ("movie.json", 4, "bad_choices"), ("movie.json", 5, "duplicate_choices"),
                           ("movie.json", 6, "answer_not_in_choices"), ("movie.json", 7, "order_sensitive")]
    assert [question.text for question in bank.questions] == ["A good question?"]


def test_an_unreadable_file_is_a_problem_not_a_crash(tmp_path):
    bank = bank_from(tmp_path, {"movie": [record("Fine?")]})
    (tmp_path / "nostalgia.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "brain-teasers.json").write_text('{"question": "a dict"}', encoding="utf-8")
    bank = load(tmp_path, tmp_path / "review.json")
    assert ("nostalgia.json", -1, "unreadable_file") in codes(bank)
    assert ("brain-teasers.json", -1, "not_a_list") in codes(bank)
    assert len(bank.questions) == 1


def test_whole_set_choices_are_marked_to_stay_last(tmp_path):
    bank = bank_from(tmp_path, {"brain-teasers": [
        record("Which is a city?", "None of these", ["Ocean", "None of these", "Mountain", "River"], "brain-teasers"),
        record("Which are cities?", "All of the above", ["Paris", "Rome", "All of the above", "Lima"], "brain-teasers"),
    ]})
    assert sorted(question.last for question in bank.questions) == [("All of the above",), ("None of these",)]


# --- Duplicates, groups and topics --------------------------------------------------------------

def test_exact_duplicates_keep_one_copy_and_conflicting_ones_are_dropped(tmp_path):
    bank = bank_from(tmp_path, {
        "movie": [record("Capital of France?"), record("Which film had Gabbar?", "Sholay",
                                                       ["Sholay", "Deewar", "Don", "Zanjeer"])],
        "movie-clue": [record("capital of  FRANCE", category="movie-clue"),
                       record("Which film had Gabbar?", "Deewar", ["Sholay", "Deewar", "Don", "Zanjeer"],
                              "movie-clue")],
    })
    found = codes(bank)
    assert ("movie-clue.json", 0, "duplicate") in found or ("movie.json", 0, "duplicate") in found
    assert ("movie.json", 1, "conflicting_duplicate") in found
    assert ("movie-clue.json", 1, "conflicting_duplicate") in found
    assert [question.answer for question in bank.questions] == ["Paris"]


def test_near_duplicates_share_a_group_and_answers_name_topics(tmp_path):
    sholay = ["Sholay", "Deewar", "Don", "Zanjeer"]
    bank = bank_from(tmp_path, {"movie": [
        record("In which film does Gabbar Singh ask how many men there were?", "Sholay", sholay),
        record("In which film does Gabbar Singh ask how many men were there?", "Sholay", sholay),
        record("Which 1975 film was set in the village of Ramgarh?", "Sholay", sholay),
        record("In which film does Gabbar Singh ask how many men there were in Ramgarh?", "Deewar", sholay),
    ]})
    by_text = {question.text: question for question in bank.questions}
    first = by_text["In which film does Gabbar Singh ask how many men there were?"]
    second = by_text["In which film does Gabbar Singh ask how many men were there?"]
    other = by_text["Which 1975 film was set in the village of Ramgarh?"]
    different = by_text["In which film does Gabbar Singh ask how many men there were in Ramgarh?"]
    assert first.group == second.group == min(first.id, second.id)
    assert other.group == other.id and different.group == different.id, "a different answer is never a duplicate"
    assert first.topic == other.topic == "sholay" and different.topic == "deewar"


def test_brain_teasers_have_no_topic(tmp_path):
    bank = bank_from(tmp_path, {"brain-teasers": [record("What has keys but no locks?", "Piano",
                                                         ["Piano", "Door", "Map", "Car"], "brain-teasers")]})
    assert bank.questions[0].topic is None


# --- Review and versions --------------------------------------------------------------------

def test_review_excludes_questions_without_touching_the_files(tmp_path):
    bad = record("A question with a wrong answer?")
    review = [{"id": question_id("movie", bad["question"]), "file": "movie.json", "index": 0, "reason": "Wrong."}]
    bank = bank_from(tmp_path, {"movie": [bad, record("A fine question?")]}, review)
    assert codes(bank) == [("movie.json", 0, "excluded_in_review")]
    assert [question.text for question in bank.questions] == ["A fine question?"]
    assert json.loads((tmp_path / "movie.json").read_text(encoding="utf-8"))[0] == bad


def test_the_version_follows_content_not_file_order(tmp_path):
    rows = [record("First?"), record("Second?", "Rome")]
    version = bank_from(tmp_path, {"movie": rows}).version
    assert bank_from(tmp_path, {"movie": rows[::-1]}).version == version
    assert bank_from(tmp_path, {"movie": [rows[0], record("Second?", "Oslo")]}).version != version
    assert version.startswith("b") and len(version) == 13


@pytest.mark.parametrize("category", list(CATEGORIES))
def test_each_file_holds_only_its_own_category(category):
    rows = json.loads((QUESTION_DIR / f"{category}.json").read_text(encoding="utf-8"))
    assert {row["category"] for row in rows} == {category}
