"""Quiz Battle in the account's content language (Phase 5D): the bilingual bank against the one it replaced
(IDs, exclusions, duplicates, answers and whole-set choices), which wording a match copies and keeps, letters,
timers, scores and companions' answers in both languages, question history across languages, matches saved
before there was a content language, and table talk that still follows what the user writes."""
import hashlib
import json
import re
from collections import Counter
from random import Random
from uuid import uuid4

import pytest

from app.games import localized
from app.games.base import IllegalMove
from app.games.quiz import rules, selection
from app.games.quiz.bank import CATEGORIES, QUESTION_DIR, REVIEW_FILE, default_bank, normalize, question_id
from app.games.quiz.engine import QuizBattle
from app.services import games as service
from tests.test_language import directive
from tests.test_quiz_api import (ADULT, START, Clock, advance, answer, arrange, create, finish, keys, next_question,
                                 play_question, read, saved)

# The untranslated bank's version and the order of its playable IDs, from before the migration.
OLD_VERSION, PLAYABLE_IDS = "b8b12beeac56c", "3b09ba6edb74c93e"
DEVANAGARI = range(0x0900, 0x0980)
PLACEHOLDER = re.compile(r"TODO|TBD|XXX|\?\?\?|[\[\]{}<>]")


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(service, "now_ms", clock)
    monkeypatch.setattr(service, "new_rng", lambda: Random(7))
    monkeypatch.setattr(service.settings, "rate_limits_enabled", False)
    return clock


def digest(items):
    return hashlib.sha256("\n".join(items).encode()).hexdigest()[:16]


def position(question, text):
    """Where `text` sits among the question's choices, in whichever language it is written."""
    for language in question.languages:
        choices = question.in_language(language).choices
        if text in choices:
            return choices.index(text)
    raise AssertionError(f"{text!r} is not a choice of {question.id}")


def profile(preference):
    return {key: value for key, value in {**ADULT, "preferred_language": preference}.items() if value is not None}


def played(language, length=10, seed=3, companions=("aarav", "maa"), category="mixed"):
    return QuizBattle().setup([], {"category": category, "length": length}, list(companions), Random(seed), language)


def right_text(item):
    return next(option["text"] for option in item["options"] if option["id"] == item["answer"])


# --- The bank --------------------------------------------------------------------------------

def test_every_playable_question_reads_in_both_languages_with_its_answer_in_place():
    bank = default_bank()
    for question in bank.questions:
        own = "english" if question.category == "brain-teasers" else "hinglish"
        assert question.language == own and question.languages == localized.LANGUAGES, question.id
        assert question.in_language(own) == question and question.id == question_id(question.category, question.text)
        answer_at = question.choices.index(question.answer)
        last_at = [question.choices.index(choice) for choice in question.last]
        for language in localized.LANGUAGES:
            shown = question.in_language(language)
            assert (shown.id, shown.category, shown.group, shown.topic) == (
                question.id, question.category, question.group, question.topic)
            assert shown.choices.index(shown.answer) == answer_at, question.id
            assert [shown.choices.index(choice) for choice in shown.last] == last_at, question.id
            assert len({choice.casefold() for choice in shown.choices}) == len(question.choices), question.id
            for text in (shown.text, shown.answer, *shown.choices):
                assert text.strip() == text and text, question.id
                assert not any(ord(char) in DEVANAGARI for char in text), question.id
                assert not PLACEHOLDER.search(text), question.id


def test_no_two_questions_read_the_same_in_either_language():
    bank = default_bank()
    for language in localized.LANGUAGES:
        texts = Counter((question.category, normalize(question.in_language(language).text))
                        for question in bank.questions)
        assert max(texts.values()) == 1, language


def test_the_bank_kept_its_ids_exclusions_and_duplicates():
    bank = default_bank()
    assert (bank.read, len(bank.questions)) == (1_207, 1_172)
    assert digest(question.id for question in bank.questions) == PLAYABLE_IDS
    assert bank.version != OLD_VERSION
    problems = Counter(problem.code for problem in bank.problems)
    assert problems == {"excluded_in_review": 26, "duplicate": 9}
    review = json.loads(REVIEW_FILE.read_text(encoding="utf-8"))
    excluded = {entry["id"] for entry in review["exclude"]}
    assert {problem.question for problem in bank.problems if problem.code == "excluded_in_review"} == excluded
    assert not excluded & set(bank.by_id), "an excluded question is playable in no language"
    rows = {category: json.loads((QUESTION_DIR / f"{category}.json").read_text(encoding="utf-8"))
            for category in CATEGORIES}
    copies = Counter(row["id"] for category in CATEGORIES for row in rows[category])
    assert sum(count - 1 for count in copies.values()) == 9

    def said(row):
        """The question, its answer and its choices, each with its translation. Copies may order choices differently."""
        pair = lambda value: (" ".join(value["en"].split()), " ".join(value["hinglish"].split()))
        return pair(row["question"]), pair(row["answer"]), frozenset(map(pair, row["choices"]))

    for problem in (problem for problem in bank.problems if problem.code == "duplicate"):
        twins = [row for row in rows[problem.file.removesuffix(".json")] if row["id"] == problem.question]
        # Every copy of a question says the same thing in both languages, whatever its line breaks.
        assert len(twins) >= 2 and len({said(row) for row in twins}) == 1, problem.question


# The letter series whose trick is its own English wording: W-L-C-N-I-T are the first letters of "Which Letter
# Comes Next In This", so the answer is S, for Series. A translation loses the trick, so with the project
# owner's approval its Hinglish wording frames the English question instead of translating it.
LETTER_SERIES = "qfe21b8e8b1d24db1"


def test_the_letter_series_keeps_its_english_question_inside_the_hinglish():
    bank = default_bank()
    question = bank.by_id[LETTER_SERIES]
    english = "Which letter comes next in this series:\nW-L-C-N-I-T-?"
    assert (question.category, question.language, question.text, question.answer) == (
        "brain-teasers", "english", english, "S")
    assert question.id == question_id("brain-teasers", english) and question.group == LETTER_SERIES
    words, letters = english.split(":")[0].split(), english.split()[-1].rstrip("-?")
    assert "-".join(word[0].upper() for word in words[:-1]) == letters and words[-1][0].upper() == "S"
    hinglish = question.in_language("hinglish")
    assert hinglish.text == "Ek puzzle card par likha hai:\n'Which letter comes next in this series: W-L-C-N-I-T-?'\nIska jawaab kya hai?"
    assert " ".join(english.split()) in " ".join(hinglish.text.split()), "the whole English question is shown"
    assert (hinglish.answer, hinglish.choices) == (question.answer, question.choices)
    assert rules.seconds_for(hinglish.text) == rules.seconds_for(question.text) == 30
    # Both copies in the file carry the same wording, and the question is still played, not excluded.
    rows = json.loads((QUESTION_DIR / "brain-teasers.json").read_text(encoding="utf-8"))
    assert [row["question"]["hinglish"] for row in rows if row["id"] == LETTER_SERIES] == [hinglish.text] * 2
    excluded = {entry["id"] for entry in json.loads(REVIEW_FILE.read_text(encoding="utf-8"))["exclude"]}
    assert LETTER_SERIES not in excluded and LETTER_SERIES in {question.id for question in bank.questions}


# --- Which wording a match copies -------------------------------------------------------------

@pytest.mark.parametrize("preference, language", [("english", "english"), ("hindi", "hinglish"),
                                                  ("hinglish", "hinglish"), (None, "english")])
def test_a_quiz_shows_questions_in_the_accounts_content_language(local_client, preference, language):
    with local_client() as client:
        assert client.put("/profile", json=profile(preference)).status_code == 200
        match = next_question(client, create(client, "aarav", "maa", length=5)).json()
        state, again = saved(client, match), read(client, match)
    bank = default_bank()
    assert state["content_language"] == language and state["bank"] == bank.version
    for item in state["questions"]:
        wording = bank.by_id[item["id"]].in_language(language)
        assert item["text"] == wording.text and right_text(item) == wording.answer
        assert sorted(option["text"] for option in item["options"]) == sorted(wording.choices)
        assert item["seconds"] == rules.seconds_for(wording.text)
    shown = match["position"]["question"]
    first = state["questions"][0]
    assert shown == again["position"]["question"] == rules.public_question(first)
    assert shown["text"] == first["text"] and shown["options"] == first["options"]
    # Plain strings only: no wording of the other language is stored or sent, and the answer stays hidden.
    for value in (state, match, again):
        assert '"en":' not in json.dumps(value) and '"hinglish":' not in json.dumps(value)
    assert not keys(match["position"]) & {"answer", "answers", "plans", "option"}


@pytest.mark.parametrize("preference", ["french", "", "en", "hi", None, 3])
def test_an_unknown_preference_gets_english_questions(preference):
    state = played(preference, length=5)
    bank = default_bank()
    assert state["content_language"] == "english"
    assert all(item["text"] == bank.by_id[item["id"]].in_language("english").text for item in state["questions"])


def test_the_language_never_changes_which_questions_come_up_or_which_letter_is_right():
    for seed in range(8):
        english, hinglish = played("english", 20, seed), played("hinglish", 20, seed)
        assert [item["id"] for item in english["questions"]] == [item["id"] for item in hinglish["questions"]]
        bank = default_bank()
        for en, hi in zip(english["questions"], hinglish["questions"]):
            question = bank.by_id[en["id"]]
            assert en["answer"] == hi["answer"]
            # Each letter holds the same choice of the bank question in both languages.
            assert [position(question, option["text"]) for option in en["options"]] == [
                position(question, option["text"]) for option in hi["options"]]
            assert (en["seconds"], hi["seconds"]) == (rules.seconds_for(en["text"]), rules.seconds_for(hi["text"]))


@pytest.mark.parametrize("seed", range(6))
def test_a_whole_set_choice_stays_last_in_both_languages(seed):
    special = [question for question in default_bank().questions if question.last]
    assert len(special) == 8
    for question in special:
        letters = {}
        for language in localized.LANGUAGES:
            shown = question.in_language(language)
            options, letters[language] = rules.shuffled(shown, Random(seed))
            assert [option["text"] for option in options[-len(shown.last):]] == list(shown.last), question.id
        assert letters["english"] == letters["hinglish"], question.id


# --- Playing in either language ---------------------------------------------------------------

def binary_question():
    return next(question for question in default_bank().questions
                if question.id == "q020d02e6233bc30f")     # "True" or "False", "Sahi" or "Galat"


@pytest.mark.parametrize("correct", [True, False])
def test_a_two_choice_question_plays_the_same_in_both_languages(correct):
    question = binary_question()
    results = {}
    for preference in ("english", "hinglish"):
        state = rules.new_state([question], "brain-teasers", ["aarav", "maa"], "btest", Random(1), preference)
        item = state["questions"][0]
        assert [option["id"] for option in item["options"]] == ["a", "b"]
        assert {option["text"] for option in item["options"]} == set(question.in_language(preference).choices)
        state = rules.show_next(state, 10_000, Random(2))
        letter = item["answer"] if correct else next(option["id"] for option in item["options"]
                                                      if option["id"] != item["answer"])
        with pytest.raises(IllegalMove):
            rules.answer(state, 0, "c", 11_000, Random(3))
        state = rules.answer(state, 0, letter, 11_000, Random(3))
        state, facts = rules.close(state, state["questions"][0]["deadline"])
        results[preference] = (item["answer"], facts["right"], facts["wrong"], facts["missed"],
                               [(tally["points"], tally["right"], tally["wrong"]) for tally in state["scores"]])
        assert (0 in facts["right"]) == correct
    assert results["english"] == results["hinglish"]


def test_scores_and_companions_answers_do_not_depend_on_the_language():
    """The same match played in each language, the user answering the same letters: the same companions'
    answers and scores. Only the time allowed and when companions lock in follow the words' length."""
    finals = {}
    for preference in ("english", "hinglish"):
        state = played(preference, length=10, seed=11, companions=("aarav", "maa", "papa"))
        chosen = []
        for number in range(10):
            now = START + number * 60_000
            state = rules.show_next(state, now, Random(100 + number))
            item = rules.current(state)
            assert item["deadline"] - now == rules.seconds_for(item["text"]) * 1000
            letter = item["answer"] if number % 3 else next(option["id"] for option in item["options"]
                                                            if option["id"] != item["answer"])
            state = rules.answer(state, 0, letter, now + 4_000, Random(200 + number))
            state, _ = rules.close(state, rules.current(state)["deadline"])
            chosen.append([given and given["option"] for given in rules.current(state)["answers"]])
        finals[preference] = chosen, [{key: tally[key] for key in tally if key != "time_ms"} for tally in state["scores"]]
        assert state["phase"] == rules.OVER
    assert finals["english"] == finals["hinglish"]
    assert finals["english"][1][0]["right"] == 6


def test_a_translation_moves_a_questions_time_by_one_step_at_most():
    """The time allowed follows the words shown, by the rule it always used. A question shown in the language
    it was written in keeps its old time; in the other it gains or loses at most one 5-second step."""
    changed = Counter()
    for question in default_bank().questions:
        own = rules.seconds_for(question.text)
        other = rules.seconds_for(question.in_language("english" if question.language == "hinglish" else "hinglish").text)
        assert rules.BASE_SECONDS <= other <= rules.MAX_SECONDS
        changed[question.category, other - own] += 1
    assert {step for _, step in changed} == {-5, 0, 5}
    assert all(step == 0 for category, step in changed if category != "brain-teasers")
    assert changed["brain-teasers", 5] + changed["brain-teasers", -5] < 0.1 * 372


def test_companions_never_see_the_answer_before_the_question_closes_in_hinglish(local_client, clock):
    with local_client() as client:
        client.put("/profile", json=profile("hinglish"))
        match = next_question(client, create(client, "aarav", "maa")).json()
        clock.advance(3000)
        mine = answer(client, match, "a").json()
    for response in (match, mine):
        position_now = response["position"]
        assert position_now["phase"] == "question" and position_now["reveal"] is None
        assert not keys(position_now) & {"answer", "answers", "plans", "option"}
        assert all(move["seat"] == 0 for move in response["moves"])


# --- History and saved matches ----------------------------------------------------------------

@pytest.mark.parametrize("first, second", [("english", "hinglish"), ("hinglish", "english")])
def test_a_question_seen_in_one_language_counts_as_seen_in_the_other(local_client, clock, first, second):
    with local_client() as client:
        client.put("/profile", json=profile(first))
        earlier = finish(client, clock, create(client, category="movie", length=10))
        client.put("/profile", json=profile(second))
        later = create(client, category="movie", length=10)
        before, after = saved(client, earlier), saved(client, later)
    shown = {item["id"] for item in before["questions"]}
    assert (before["content_language"], after["content_language"]) == (first, second)
    assert len(shown) == 10 and not shown & {item["id"] for item in after["questions"]}
    seen, _ = selection.history([("finished", before)])
    assert set(seen) == shown


def test_changing_the_preference_mid_match_keeps_the_quizs_language(local_client, clock):
    with local_client() as client:
        client.put("/profile", json=profile("english"))
        match = play_question(client, clock, create(client, length=5))
        client.put("/profile", json=profile("hinglish"))
        match = next_question(client, match).json()
        state = saved(client, match)
        fresh = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": uuid4().hex}).json()
        restarted = saved(client, fresh)
    bank = default_bank()
    assert state["content_language"] == "english"
    assert match["position"]["question"]["text"] == bank.by_id[state["questions"][1]["id"]].in_language("english").text
    # A restart is a new match, which takes the preference saved by then.
    assert restarted["content_language"] == "hinglish"
    assert all(item["text"] == bank.by_id[item["id"]].in_language("hinglish").text for item in restarted["questions"])


def as_written_before(state):
    """A state as the untranslated bank would have saved it: each question in its own wording, the same
    letters, the old bank version and no content language."""
    bank = default_bank()
    state.pop("content_language")
    state["bank"] = OLD_VERSION
    for item in state["questions"]:
        question = bank.by_id[item["id"]]
        item["text"] = question.text
        for option in item["options"]:
            option["text"] = question.choices[position(question, option["text"])]


def test_a_quiz_saved_before_content_languages_plays_on_as_written(local_client, clock):
    with local_client() as client:
        client.put("/profile", json=profile("english"))
        match = arrange(client, create(client, "aarav", "maa", category="nostalgia", length=5), as_written_before)
        stored = saved(client, match)
        again = read(client, match)
        untouched = saved(client, match)
        finished = finish(client, clock, match, correct=True)
        state = saved(client, finished)
        fresh = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": uuid4().hex}).json()
        restarted = saved(client, fresh)
    bank = default_bank()
    assert untouched == stored and again["status"] == "active"
    assert "content_language" not in state and state["bank"] == OLD_VERSION
    for item in state["questions"]:
        question = bank.by_id[item["id"]]
        assert question.language == "hinglish" and item["text"] == question.text
        assert right_text(item) == question.answer
    assert finished["status"] == "completed" and state["scores"][0]["right"] == 5
    review = finished["position"]["review"]
    assert [entry["text"] for entry in review] == [item["text"] for item in state["questions"]]
    assert restarted["content_language"] == "english" and restarted["bank"] == bank.version


def test_a_new_quiz_saves_and_restores_its_language(local_client, clock):
    with local_client() as client:
        client.put("/profile", json=profile("hindi"))
        match = next_question(client, create(client, category="brain-teasers", length=5)).json()
    with local_client() as client:
        again = read(client, match)
        state = saved(client, match)
    bank = default_bank()
    assert state["content_language"] == "hinglish" and rules.validate(json.loads(json.dumps(state))) == state
    assert again["position"]["question"] == match["position"]["question"]
    assert match["position"]["question"]["text"] == bank.by_id[state["questions"][0]["id"]].in_language("hinglish").text


# --- Table talk -------------------------------------------------------------------------------

def test_english_questions_with_hinglish_table_talk(local_client, clock, fake_models):
    with local_client() as client:
        client.put("/profile", json=profile("english"))
        match = next_question(client, create(client)).json()
        clock.advance(match["position"]["deadline_in_ms"] + 1000)
        match = advance(client, match).json()
        talk = client.post(f"/games/matches/{match['id']}/chat",
                           json={"message": "Yaar ye wala toh bahut mushkil tha, tumhe pata tha?",
                                 "turn_id": uuid4().hex})
        prompt = fake_models["chat"].invoke.call_args.args[0][0].content
        state = saved(client, match)
    item = state["questions"][0]
    english = default_bank().by_id[item["id"]].in_language("english")
    assert talk.status_code == 200, talk.text
    # The table answers in the language the user writes; the question stays in the match's language.
    assert directive(prompt) == "hinglish"
    assert f'Last question: "{english.text}" The answer was "{english.answer}".' in prompt
    assert state["content_language"] == "english" and item["text"] == english.text
