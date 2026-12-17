"""Would You Rather in the account's content language: the bilingual question bank, which wording a match
shows and keeps, option letters and flips in both languages, matches saved before there was a content
language, question history across languages, what companions are given to choose on, and what still
follows the language the user writes in (the explanations, the hints)."""
import hashlib
import json
from collections import Counter
from random import Random
from uuid import uuid4

import pytest

from app.games.would_you_rather import bank, rules, selection
from app.personas import social
from app.services import games as service
from app.services import truth_or_dare, would_you_rather
from eval.would_you_rather import CASES, bank_question, opened
from tests.test_truth_or_dare_api import arrange
from tests.test_would_you_rather_api import (ADULT, FIRST, SECOND, USER, choices, create, events, move, question,
                                             read, saved, spoken, table)  # noqa: F401 (table is a fixture)

START = 1_800_000_000_000


@pytest.fixture(autouse=True)
def steady(monkeypatch):
    monkeypatch.setattr(service, "now_ms", lambda: START)
    monkeypatch.setattr(service, "new_rng", lambda: Random(7))
    monkeypatch.setattr(service.settings, "rate_limits_enabled", False)
    truth_or_dare._writing.clear()
    would_you_rather._choosing.clear()


def digest(items):
    return hashlib.sha256("\n".join(items).encode()).hexdigest()[:16]


def shown_order(question, flipped):
    return [question.option_b, question.option_a] if flipped else [question.option_a, question.option_b]


def played(preference, rounds=1, seen=None, seed=5, companions=("aarav", "meera"), category=bank.MIXED):
    """A table that has been shown `rounds` bank questions, skipping all but the last."""
    rng = Random(seed)
    state = rules.new_state(list(companions), preference, category, 0)
    for number in range(rounds):
        state = rules.play(state, rules.Next(), rules.Context(now=1_000 + number, rng=rng, seen=seen or {}, adult=True))
        if number < rounds - 1:
            state = rules.play(state, rules.Skip(), rules.Context(now=1_000 + number, rng=rng, adult=True))
    return state


def asked(state):
    """(question text, options) of every bank question shown in the match, from its public record."""
    return [(event["text"], event["options"]) for event in state["events"] if event["type"] == "question"]


# --- The bank ------------------------------------------------------------------------------

def test_every_question_reads_in_english_and_keeps_its_hinglish():
    loaded = bank.load()
    assert len(loaded.questions) == 2000 and not loaded.rejected
    english_questions, english_pairs = set(), set()
    for question in loaded.questions:
        english, hinglish = question.in_language("english"), question.in_language("hinglish")
        assert (english.language, hinglish.language, question.language) == ("english", "hinglish", "hinglish")
        assert hinglish == question and english.question != question.question, question.id
        assert (english.id, english.persona, english.category, english.group_safe, english.adults_only) == (
            question.id, question.persona, question.category, question.group_safe, question.adults_only)
        for text in (english.question, english.option_a, english.option_b):
            assert text and text == " ".join(text.split()), question.id
            assert not any("ऀ" <= char <= "ॿ" for char in text), question.id
        assert english.option_a.casefold() != english.option_b.casefold(), question.id
        if question.question.endswith("?"):
            assert english.question.endswith("?"), question.id
        english_questions.add(" ".join(english.question.casefold().split()))
        english_pairs.add(frozenset((english.option_a.casefold(), english.option_b.casefold())))
    assert len(english_questions) == len(english_pairs) == 2000


def test_translation_changed_no_persona_category_or_flag():
    questions = bank.load().questions
    assert digest(f"{question.id}|{question.persona}|{question.category}|{question.group_safe}|"
                  f"{question.adults_only}" for question in questions) == "04ba9cd5cebe1b1a"
    assert Counter(question.persona for question in questions) == {
        "universal": 1100, "aarav": 100, "meera": 100, "arjun": 100, "ananya": 100, "papa": 100, "maa": 100,
        "kabir": 100, "aditya": 100, "kiara": 100}
    assert Counter(question.category for question in questions) == {
        "love_romance": 250, "funny_relatable": 220, "logical_dilemmas": 200, "emotional_choices": 180,
        "family_parents": 150, "moral_ethics": 150, "friendship_loyalty": 150, "career_money": 150,
        "impossible_choices": 100, "childhood_nostalgia": 100, "travel_adventure": 100, "entertainment_gaming": 100,
        "lifestyle_everyday": 100, "superpowers_fantasy": 50}
    assert Counter((question.group_safe, question.adults_only) for question in questions) == {
        (True, False): 1526, (False, True): 354, (True, True): 61, (False, False): 59}


@pytest.mark.parametrize("question_id, a, b", [
    ("wyr_universal_0666", ("Zyada salary", "Higher salary"), ("Kam salary", "Lower salary")),
    ("wyr_universal_0946", ("Front row", "front row"), ("Back row", "back row")),
    ("wyr_universal_1094", ("Warm gloves", "Warm gloves"), ("Cool water", "Cool water")),
])
def test_option_a_says_the_same_thing_in_both_languages(question_id, a, b):
    # A spot check of the A/B mapping on questions whose options name the difference outright.
    question = bank.load().by_id(question_id)
    english = question.in_language("english")
    assert a[0] in question.option_a and a[1] in english.option_a
    assert b[0] in question.option_b and b[1] in english.option_b


# --- Which wording a match shows -----------------------------------------------------------

@pytest.mark.parametrize("preference, language", [("english", "english"), ("hindi", "hinglish"),
                                                  ("hinglish", "hinglish"), (None, "english")])
def test_a_match_shows_questions_in_the_accounts_content_language(local_client, table, preference, language):
    profile = {**ADULT, "preferred_language": preference}
    with local_client() as client:
        stored = client.put("/profile", json={key: value for key, value in profile.items() if value is not None})
        assert stored.status_code == 200, stored.text
        match = question(client, "papa", "maa")
        state, again = saved(client, match), read(client, match)
    found = bank.load().by_id(state["turn"]["question"]["id"])
    wording = found.in_language(language)
    shown = match["position"]["round"]["question"]
    assert shown["text"] == wording.question and shown["options"] == shown_order(wording, state["turn"]["flipped"])
    assert again["position"]["round"]["question"] == shown and asked(state) == [(shown["text"], shown["options"])]
    assert state["content_language"] == language and state["language"] == (preference or "english")
    assert '"en":' not in json.dumps(state) and '"en":' not in json.dumps(again)


@pytest.mark.parametrize("preference", ["french", "", "en", "hi"])
def test_an_unknown_preference_gets_english_questions(preference):
    state = played(preference)
    found = bank.load().by_id(state["turn"]["question"]["id"])
    assert state["content_language"] == "english"
    assert state["turn"]["question"]["text"] == found.in_language("english").question


def test_changing_the_preference_mid_match_keeps_the_matchs_language(local_client, table):
    with local_client() as client:
        client.put("/profile", json={**ADULT, "preferred_language": "english"})
        match = question(client, "papa", "maa")
        client.put("/profile", json=ADULT)
        match = move(client, match, {"type": "next"})
        state = saved(client, match)
        fresh = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": uuid4().hex}).json()
        restarted = saved(client, fresh)
    shown = asked(state)
    assert len(shown) == 2 and (state["content_language"], state["language"]) == ("english", "english")
    for (text, options), (question_id, _) in zip(shown, state["shown"]):
        english = bank.load().by_id(question_id).in_language("english")
        assert text == english.question and sorted(options) == sorted([english.option_a, english.option_b])
    # A restart begins a new match, which takes the preference saved by then.
    assert (restarted["content_language"], restarted["language"]) == ("hinglish", "hinglish")


@pytest.mark.parametrize("preference", ["english", "hinglish"])
def test_a_match_saved_before_content_languages_shows_questions_as_written(local_client, table, preference):
    with local_client() as client:
        client.put("/profile", json={**ADULT, "preferred_language": preference})
        match = arrange(client, create(client, "papa", "maa"), lambda state: state.pop("content_language"))
        match = move(client, match, {"type": "next"})
        state = saved(client, match)
    found = bank.load().by_id(state["turn"]["question"]["id"])
    shown = match["position"]["round"]["question"]
    assert shown["text"] == found.question and shown["options"] == shown_order(found, state["turn"]["flipped"])
    # Its conversational `language` is never read as a content language, and none is added later.
    assert "content_language" not in state and state["language"] == preference and found.language == "hinglish"


@pytest.mark.parametrize("stored", ["french", None, 3])
def test_a_content_language_the_rules_dont_know_shows_questions_as_written(stored):
    state = rules.new_state(["aarav", "meera"], "english", bank.MIXED, 0)
    state["content_language"] = stored
    state = rules.play(state, rules.Next(), rules.Context(now=1_000, rng=Random(5), adult=True))
    found = bank.load().by_id(state["turn"]["question"]["id"])
    assert state["turn"]["question"]["text"] == found.question
    assert state["turn"]["options"] == shown_order(found, state["turn"]["flipped"])


# --- Letters and flips ---------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(12))
def test_a_flip_and_its_letters_are_the_same_in_both_languages(seed):
    english, hinglish = played("english", seed=seed), played("hinglish", seed=seed)
    assert english["turn"]["question"]["id"] == hinglish["turn"]["question"]["id"]
    assert english["turn"]["flipped"] == hinglish["turn"]["flipped"]
    found = bank.load().by_id(english["turn"]["question"]["id"])
    flipped = english["turn"]["flipped"]
    assert english["turn"]["options"] == shown_order(found.in_language("english"), flipped)
    assert hinglish["turn"]["options"] == shown_order(found, flipped)
    picked = {}
    for name, state in (("english", english), ("hinglish", hinglish)):
        state = rules.play(state, rules.Vote("B"), rules.Context(now=2_000, rng=Random(seed), adult=True))
        state = rules.voted(state, 1, "A", "Mine.", rng=Random(seed))
        state = rules.voted(state, 2, "B", "Mine too.", rng=Random(seed))
        assert state["turn"]["revealed"] and state["turn"]["tally"]["A"] == 1 and state["turn"]["tally"]["B"] == 2
        picked[name] = {event["speaker"]: (event["option"], event["picked"]) for event in state["events"]
                        if event.get("option")}
    # The same letter is the same option of the bank question, whichever language it was read in.
    bank_letter = lambda option, flipped: option if not flipped else "AB"[option == "A"]
    for seat in (0, 1, 2):
        letter = picked["english"][seat][0]
        assert letter == picked["hinglish"][seat][0]
        own = bank_letter(letter, flipped)
        assert picked["english"][seat][1] == getattr(found.in_language("english"), f"option_{own.lower()}")
        assert picked["hinglish"][seat][1] == getattr(found, f"option_{own.lower()}")


def test_choices_come_from_each_companions_own_turn_and_read_in_the_matchs_language(local_client, table):
    table.picks = {"papa": "A", "maa": "B"}
    with local_client() as client:
        client.put("/profile", json={**ADULT, "preferred_language": "english"})
        match = spoken(client, question(client, "papa", "maa"))
        match = move(client, match, {"type": "vote", "option": "B"})
        state = saved(client, match)
    found = bank.load().by_id(state["turn"]["question"]["id"])
    english = found.in_language("english")
    options = match["position"]["round"]["question"]["options"]
    assert options == shown_order(english, state["turn"]["flipped"])
    assert choices(match) == {USER: "B", FIRST: "A", SECOND: "B"}
    assert [(event["option"], event["picked"]) for event in events(match, "vote")] == [("A", options[0]),
                                                                                        ("B", options[1])]
    for key in ("papa", "maa"):
        [index] = table.prompts_of(key)
        prompt = table.heard[index]
        # The companion chooses on the words the user read, with the letters the user saw.
        assert f"{json.dumps(english.question)}. A: {json.dumps(options[0])}. B: {json.dumps(options[1])}." in prompt
        assert found.question not in prompt and found.option_a not in prompt
        assert "Write in english." in prompt


# --- Question history ----------------------------------------------------------------------

def test_the_language_never_changes_which_questions_come_up():
    english, hinglish = played("english", rounds=6), played("hinglish", rounds=6)
    assert [item[0] for item in english["shown"]] == [item[0] for item in hinglish["shown"]]
    assert len(english["shown"]) == 6
    for (en_text, en_options), (hi_text, hi_options), (question_id, _) in zip(asked(english), asked(hinglish),
                                                                               english["shown"]):
        found = bank.load().by_id(question_id)
        assert en_text == found.in_language("english").question and hi_text == found.question
        assert sorted(en_options) == sorted([found.in_language("english").option_a,
                                             found.in_language("english").option_b])
        assert sorted(hi_options) == sorted([found.option_a, found.option_b])


@pytest.mark.parametrize("first, second", [("english", "hinglish"), ("hinglish", "english")])
def test_a_question_seen_in_one_language_counts_as_seen_in_the_other(first, second):
    earlier = played(first, rounds=6)
    seen = selection.exposure([earlier])
    later = played(second, rounds=6, seen=seen)
    assert len(seen) == 6 and not set(seen) & {question_id for question_id, _ in later["shown"]}


def test_ending_a_match_erases_its_words_in_either_language():
    for preference in ("english", "hinglish"):
        state = rules.end(played(preference, rounds=3), 9_000)
        assert asked(state) == [] and state["turn"]["question"]["text"] == "" and state["turn"]["options"] == ["", ""]
        assert len(state["shown"]) == 3 and state["content_language"] in ("english", "hinglish")


# --- What follows the user's own words -----------------------------------------------------

@pytest.mark.parametrize("preference, message, language", [
    ("english", "Yaar mujhe toh pahaad wala option zyada pasand hai, sach mein", "hinglish"),
    ("hinglish", "Honestly I would pick the quieter one, it sounds more relaxing", "english"),
    ("english", "मुझे तो दूसरा वाला ज़्यादा अच्छा लगता है", "hindi")])
def test_explanations_follow_the_language_the_user_writes_while_the_question_stays(preference, message, language):
    state = played(preference)
    state["events"].append({"seq": state["seq"] + 1, "speaker": rules.USER, "type": "message", "text": message,
                            "round": state["turn"]["number"]})
    plan = would_you_rather.plan_choice(state, FIRST, None, "turn-0001")
    content = "english" if preference == "english" else "hinglish"
    found = bank.load().by_id(state["turn"]["question"]["id"])
    assert plan.language == language and f"Write in {language}." in plan.context.cue
    assert state["content_language"] == content
    assert json.dumps(found.in_language(content).question) in plan.context.cue
    assert plan.choice == tuple(state["turn"]["options"])


def test_a_bank_questions_hints_come_from_its_original_wording_in_either_language():
    for found in bank.load().questions:
        for language in ("english", "hinglish"):
            wording = found.in_language(language)
            turn = {"source": "bank", "question": {"id": found.id, "text": wording.question},
                    "options": [wording.option_b, wording.option_a]}
            assert would_you_rather.theme_text(turn) == found.text, found.id


@pytest.mark.parametrize("question_id, romantic", [("wyr_universal_0210", False), ("wyr_universal_0368", True)])
def test_a_translation_neither_adds_nor_drops_a_hint(question_id, romantic):
    # wyr_universal_0210's English says "like", which the word list would take for romance; the
    # Hinglish of wyr_universal_0368 says "dil", which its English doesn't. Both keep the hints their
    # original wording gave.
    found = bank.load().by_id(question_id)
    assert found.category != "love_romance"
    assert bool(truth_or_dare.ROMANTIC.search(found.in_language("english").text)) != romantic
    cues = {}
    for language in ("english", "hinglish"):
        state = played(language, companions=("aarav",), category=found.category)
        wording = found.in_language(language)
        state["turn"].update(question={"id": found.id, "category": found.category, "persona": found.persona,
                                       "text": wording.question}, options=[wording.option_a, wording.option_b])
        cues[language] = would_you_rather.choice_cue(state, FIRST, "english")
    hint = social.SCENARIOS["romantic_question"]
    assert (hint in cues["english"]) == (hint in cues["hinglish"]) == romantic


def test_the_users_own_question_is_read_as_written():
    turn = {"source": "custom", "question": {"text": "Would you rather go on a date or stay in?"},
            "options": ["A date", "Stay in"]}
    assert would_you_rather.theme_text(turn) == "Would you rather go on a date or stay in? A date Stay in"


# --- The offline eval ------------------------------------------------------------------------

@pytest.mark.parametrize("case_id", ["logical", "family"])
def test_an_eval_case_meets_its_question_in_the_wording_play_would_show(case_id):
    case = next(case for case in CASES if case.id == case_id)
    found = bank_question(case).in_language(case.language)
    for swapped in (False, True):
        state = opened(case, swapped)
        assert state["turn"]["question"]["text"] == found.question
        assert state["turn"]["options"] == shown_order(found, swapped)
