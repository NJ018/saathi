"""Question banks with records in two languages, next to the records they already have.

The shipped banks are pinned first: counts, IDs and their order, categories, filtering and review must
read exactly as before. Then bilingual records (built here, never written to a bank file) are checked
for each game: identity, checks, duplicates, A/B and answer positions, and the saved matches built from
them. Truth or Dare's shipped prompts are bilingual since Phase 5A, Would You Rather's questions since
Phase 5B, 20 Questions' display names since Phase 5C and Quiz Battle's questions since Phase 5D, and their
matches show the account's content language (tests/test_truth_or_dare_language.py,
tests/test_would_you_rather_language.py, tests/test_twenty_questions_language.py,
tests/test_quiz_language.py); the other banks are untranslated."""
import hashlib
import json
from collections import Counter
from random import Random

import pytest

from app.games.quiz import bank as quiz_bank, rules as quiz_rules
from app.games.quiz.bank import CATEGORIES, QUESTION_DIR, REVIEW_FILE, question_id
from app.games.truth_or_dare import bank as tod_bank, rules as tod_rules, selection as tod_selection
from app.games.twenty_questions import bank as tq_bank, rules as tq_rules, wording as tq_wording
from app.games.would_you_rather import bank as wyr_bank, rules as wyr_rules
from app.graph.context import content_language


def digest(ids) -> str:
    return hashlib.sha256("\n".join(ids).encode()).hexdigest()[:16]


# --- The shipped banks read as they did -----------------------------------------------------------

def test_would_you_rather_keeps_every_question_in_its_order():
    loaded = wyr_bank.load()
    assert (len(loaded.questions), loaded.rejected) == (2_000, ())
    assert digest(question.id for question in loaded.questions) == "dd888fc76884353d"
    # Translated in Phase 5B: each question still reads its original Hinglish wording, unchanged, and now
    # also has English.
    assert all(question.language == "hinglish" and question.languages == ("english", "hinglish")
               for question in loaded.questions)
    assert digest(question.text for question in loaded.questions) == "9e81ebc0ff0bbc3e"
    assert len(loaded.eligible(["aarav", "meera"], wyr_bank.MIXED, group=True, adult=True)) == \
        len([question for question in loaded.questions if question.persona in ("universal", "aarav", "meera")
             and question.category not in wyr_bank.SENSITIVE and question.group_safe])


def test_truth_or_dare_keeps_every_prompt_in_its_order():
    loaded = tod_bank.load()
    assert (len(loaded.prompts), loaded.rejected, loaded.ignored) == (1_000, (), 0)
    assert digest(prompt.id for prompt in loaded.prompts) == "5242d6ea0aa03e60"
    assert Counter(prompt.type for prompt in loaded.prompts) == {"truth": 600, "dare": 400}
    # Translated in Phase 5A: each prompt still reads its original Hinglish wording, unchanged, and now
    # also has English.
    assert all(prompt.language == "hinglish" and prompt.languages == ("english", "hinglish") for prompt in loaded.prompts)
    assert digest(prompt.text for prompt in loaded.prompts) == "7057b0f00cdab55d"


def test_quiz_keeps_every_playable_id_exclusion_and_duplicate():
    loaded = quiz_bank.load()
    assert (loaded.read, len(loaded.questions)) == (1_207, 1_172)
    assert digest(question.id for question in loaded.questions) == "3b09ba6edb74c93e"
    assert Counter(question.category for question in loaded.questions) == {
        "brain-teasers": 372, "movie": 200, "movie-clue": 200, "nostalgia": 200, "object-guess": 200}
    excluded = sorted(problem.question for problem in loaded.problems if problem.code == "excluded_in_review")
    assert len(excluded) == 26 and digest(excluded) == "c60a7971ad7a1be8"
    assert Counter(problem.code for problem in loaded.problems) == {"duplicate": 9, "excluded_in_review": 26}
    review = json.loads(REVIEW_FILE.read_text(encoding="utf-8"))
    assert excluded == sorted(item["id"] for item in review["exclude"])


def test_quiz_questions_keep_their_original_wording_and_say_which_language_it_is():
    """Translated in Phase 5D: each record names the language it was written in (English for the brain
    teasers, Hinglish for the rest), still reads that wording, unchanged, and now also has the other. An
    unlabelled record is still given no language (test_an_unlabelled_question_is_given_no_language)."""
    loaded = quiz_bank.load()
    assert digest(question.text for question in loaded.questions) == "9dba0c356bcf2858"
    assert digest(question.answer for question in loaded.questions) == "dcb3475368f41eb1"
    assert digest("|".join(question.choices) for question in loaded.questions) == "1f3cc43c2507ff5b"
    for question in loaded.questions:
        original = "english" if question.category == "brain-teasers" else "hinglish"
        assert question.language == original and question.languages == ("english", "hinglish")
        assert question.in_language(original) == question


# Aliases added since Phase 5C with the project owner's approval, after each mystery's existing ones. The
# name pins hold without them, so they prove nothing else was added, changed or reordered.
ADDED_ALIASES = {"tq_places_008": ("cheen ki deewar",)}


def test_twenty_questions_keeps_every_mystery_and_name():
    loaded = tq_bank.load()
    assert (len(loaded.mysteries), loaded.rejected) == (180, ())
    assert digest(mystery.id for mystery in loaded.mysteries) == "405c69efd684a4b0"
    # Named in English and Hinglish since Phase 5C. Every answer and name is the one it was: the English
    # display name is the canonical answer, and the Hinglish one is a name the mystery already had.
    assert digest(mystery.answer for mystery in loaded.mysteries) == "99a23d10e48063f1"
    added = {mystery.id: mystery.names[-len(ADDED_ALIASES[mystery.id]):] for mystery in loaded.mysteries
             if mystery.id in ADDED_ALIASES}
    assert added == ADDED_ALIASES
    assert digest("|".join(name for name in mystery.names if name not in ADDED_ALIASES.get(mystery.id, ()))
                  for mystery in loaded.mysteries) == "b067e5ad6af62e1c"
    for mystery in loaded.mysteries:
        assert [language for language, _ in mystery.display] == ["english", "hinglish"]
        assert mystery.display_name("english") == mystery.answer
        assert tq_wording.name(mystery.display_name("hinglish")) in mystery.names


def test_legacy_text_is_never_relabelled():
    question = wyr_bank.read([wyr_legacy()]).questions[0]      # the shipped questions are bilingual since Phase 5B
    assert question.in_language("english") is question and question.in_language("english").language == "hinglish"
    prompt = tod_bank.read([tod_legacy()]).prompts[0]      # the shipped prompts are bilingual since Phase 5A
    assert prompt.in_language("en") is prompt and prompt.in_language("english").language == "hinglish"


# --- Would You Rather --------------------------------------------------------------------------------

def wyr(**changes):
    base = {"id": "wyr_universal_9001", "persona": "universal", "category": "career_money", "language": "hinglish",
            "question": {"en": "What would you choose in your career?", "hinglish": "Career mein tum kya choose karoge?"},
            "option_a": {"en": "More money, less free time", "hinglish": "Zyada paise, kam free time"},
            "option_b": {"en": "Less money, more time", "hinglish": "Kam paise, zyada waqt"},
            "group_safe": True, "adults_only": False}
    return {**base, **changes}


def wyr_legacy(**changes):
    base = {"id": "wyr_universal_9002", "persona": "universal", "category": "career_money", "language": "hinglish",
            "question": "Chhutti mein kya karoge?", "option_a": "Pahaad", "option_b": "Samundar",
            "group_safe": True, "adults_only": False}
    return {**base, **changes}


def test_a_bilingual_question_reads_in_its_own_language_until_asked_for_another():
    loaded = wyr_bank.read([wyr()])
    question = loaded.questions[0]
    assert loaded.rejected == ()
    assert (question.language, question.question, question.option_a, question.option_b) == (
        "hinglish", "Career mein tum kya choose karoge?", "Zyada paise, kam free time", "Kam paise, zyada waqt")
    assert question.languages == ("english", "hinglish")
    english = question.in_language("english")
    assert (english.language, english.question, english.option_a, english.option_b) == (
        "english", "What would you choose in your career?", "More money, less free time", "Less money, more time")
    assert english.id == question.id and english.category == question.category and english.persona == question.persona
    assert question.in_language(content_language("hindi")) == question.in_language("hinglish") == question


def test_an_english_first_record_keeps_english_in_its_fields():
    question = wyr_bank.read([wyr(language="english")]).questions[0]
    assert (question.question, question.option_a) == ("What would you choose in your career?", "More money, less free time")
    assert question.in_language("hinglish").option_b == "Kam paise, zyada waqt"


@pytest.mark.parametrize("changes, reason", [
    ({"option_a": {"en": "More money"}}, "option_a: no hinglish wording"),
    ({"option_b": "Kam paise, zyada waqt"}, "only some text is in both languages"),
    ({"question": {"en": "Which?", "hinglish": "Career mein tum kya choose karoge?"}}, "question length"),
    ({"option_b": {"en": "more MONEY, less free time", "hinglish": "Kam paise"}}, "the two options are the same"),
    ({"option_a": {"en": "", "hinglish": "Zyada paise"}}, "option_a: a wording is empty or not text"),
    ({"question": {"en": "What would you choose?", "hinglish": "Kya choose karoge?", "hindi": "क्या?"}},
     "question: a language other than en and hinglish"),
    ({"language": "hindi"}, "a bilingual record's language must be english or hinglish"),
    ({"option_a": ["More money", "Zyada paise"]}, "a text field isn't text"),
])
def test_bad_bilingual_records_are_left_out_never_repaired(changes, reason):
    bad = wyr(**changes)
    loaded = wyr_bank.read([bad, wyr_legacy()])
    assert [question.id for question in loaded.questions] == ["wyr_universal_9002"]
    assert loaded.rejected == ((bad["id"], reason),)


def test_a_copy_in_either_language_or_order_is_a_duplicate():
    english_copy = wyr_legacy(language="english", option_a="Less money, more time", option_b="More money, less free time")
    hinglish_copy = wyr_legacy(id="wyr_universal_9003", option_a="Zyada paise, kam free time", option_b="Kam paise, zyada waqt")
    loaded = wyr_bank.read([wyr(), english_copy, hinglish_copy])
    assert [question.id for question in loaded.questions] == ["wyr_universal_9001"]
    assert loaded.rejected == (("wyr_universal_9002", "duplicate"), ("wyr_universal_9003", "duplicate"))


def test_old_and_bilingual_records_share_one_bank_in_file_order():
    loaded = wyr_bank.read([wyr_legacy(), wyr(), wyr_legacy(id="wyr_aarav_9004", persona="aarav", option_a="Ek", option_b="Do")])
    assert [question.id for question in loaded.questions] == ["wyr_universal_9002", "wyr_universal_9001", "wyr_aarav_9004"]
    assert [len(question.wordings) for question in loaded.questions] == [0, 2, 0]
    assert len(loaded.eligible(["aarav"], "career_money", group=False, adult=True)) == 3
    assert len(loaded.eligible(["meera"], "career_money", group=False, adult=True)) == 2


def wyr_round(monkeypatch, records, seed, state=None):
    monkeypatch.setattr(wyr_bank, "load", lambda: wyr_bank.read(records))
    state = state or wyr_rules.new_state(["aarav"], "english", "career_money", 1_000)
    return wyr_rules.play(state, wyr_rules.Next(), wyr_rules.Context(now=5_000, rng=Random(seed), adult=True))


def test_a_round_shows_one_language_and_keeps_options_a_and_b_by_letter(monkeypatch):
    """An English table sees the English wording (since Phase 5B; before, every table saw the record's own).
    Whatever is shown, a flipped round shows option B first in every language, and choices are letters."""
    flips = set()
    for seed in range(8):
        state = wyr_round(monkeypatch, [wyr()], seed)
        turn = state["turn"]
        question = wyr_bank.load().by_id(turn["question"]["id"])
        assert turn["question"]["text"] == "What would you choose in your career?"
        for language in ("hinglish", "english"):
            shown = question.in_language(language)
            pair = [shown.option_b, shown.option_a] if turn["flipped"] else [shown.option_a, shown.option_b]
            if language == "english":
                assert turn["options"] == pair
            assert all(isinstance(option, str) for option in pair)
        flips.add(turn["flipped"])
        state = wyr_rules.play(state, wyr_rules.Vote("A"), wyr_rules.Context(now=6_000, rng=Random(seed), adult=True))
        assert json.loads(json.dumps(state)) == state, "a saved match holds plain text and letters only"
        assert "{'en'" not in str(state) and '"en":' not in json.dumps(state)
    assert flips == {True, False}


def test_a_match_saved_before_a_translation_keeps_its_text_and_history(monkeypatch):
    plain = wyr_legacy(id="wyr_universal_9001", question="Career mein tum kya choose karoge?",
                       option_a="Zyada paise, kam free time", option_b="Kam paise, zyada waqt")
    saved = json.loads(json.dumps(wyr_round(monkeypatch, [plain], seed=1)))
    del saved["content_language"]       # saved before Phase 5B, as every older match was
    shown = saved["turn"]["question"]["id"]
    later = wyr_round(monkeypatch, [wyr(), wyr_legacy(id="wyr_universal_9005", option_a="Ek", option_b="Do")], seed=1,
                      state=wyr_rules.play(saved, wyr_rules.Skip(), wyr_rules.Context(now=6_000, rng=Random(1), adult=True)))
    assert later["events"][0]["text"] == saved["events"][0]["text"] == "Career mein tum kya choose karoge?"
    assert later["turn"]["question"]["id"] == "wyr_universal_9005", "the translated question was already shown"
    assert shown == "wyr_universal_9001" and [item[0] for item in later["shown"]] == [shown, "wyr_universal_9005"]


# --- Truth or Dare ---------------------------------------------------------------------------------------

def tod(**changes):
    base = {"id": "papa_truth_901", "persona": "papa", "type": "truth", "target": "user", "category": "funny_playful",
            "language": "hinglish", "prompt": {"en": "What is the funniest thing about you?",
                                               "hinglish": "Tumhari sabse funny baat kya hai?"},
            "group_safe": True, "adults_only": False}
    return {**base, **changes}


def tod_legacy(**changes):
    base = {"id": "papa_dare_902", "persona": "papa", "type": "dare", "target": "user", "category": "funny_playful",
            "language": "hinglish", "prompt": "Apni favourite line gaa kar sunao.", "group_safe": True, "adults_only": False}
    return {**base, **changes}


def test_a_bilingual_prompt_keeps_its_id_type_and_owner():
    prompt = tod_bank.read([tod()]).prompts[0]
    assert (prompt.id, prompt.persona, prompt.type, prompt.text) == (
        "papa_truth_901", "papa", "truth", "Tumhari sabse funny baat kya hai?")
    assert prompt.in_language("english").text == "What is the funniest thing about you?"
    assert prompt.in_language("english").id == prompt.id and prompt.languages == ("english", "hinglish")


@pytest.mark.parametrize("changes, reason", [
    ({"prompt": {"en": "Tell me the funniest thing about you.", "hinglish": "Tumhari sabse funny baat kya hai?"}},
     "a truth must be a question"),
    ({"prompt": {"en": "Why?", "hinglish": "Tumhari sabse funny baat kya hai?"}}, "prompt length"),
    ({"prompt": {"en": "What is the funniest thing about you?"}}, "prompt: no hinglish wording"),
    ({"language": "hindi"}, "a bilingual record's language must be english or hinglish"),
    ({"prompt": 9}, "a text field isn't text"),
])
def test_bad_bilingual_prompts_are_left_out(changes, reason):
    bad = tod(**changes)
    loaded = tod_bank.read([bad, tod_legacy()])
    assert [prompt.id for prompt in loaded.prompts] == ["papa_dare_902"] and loaded.rejected == ((bad["id"], reason),)


def test_a_prompt_repeated_in_either_language_is_a_duplicate():
    loaded = tod_bank.read([tod(), tod_legacy(id="papa_truth_903", type="truth", language="english",
                                               prompt="What is the  funniest thing about YOU?")])
    assert [prompt.id for prompt in loaded.prompts] == ["papa_truth_901"]
    assert loaded.rejected == (("papa_truth_903", "duplicate"),)


def test_bilingual_prompts_are_filtered_and_spread_like_any_other():
    records = [tod(), tod(id="maa_truth_904", persona="maa", prompt={"en": "Which song makes you dance?",
                                                                     "hinglish": "Kaunsa gaana tumhe nachata hai?"}),
               tod(id="papa_truth_905", group_safe=False, prompt={"en": "Which secret snack do you hide?",
                                                                  "hinglish": "Kaunsa secret snack chhupate ho?"}),
               tod_legacy(), tod(id="papa_truth_906", target="companion")]
    loaded = tod_bank.read(records)
    assert loaded.ignored == 1 and loaded.rejected == ()
    assert [prompt.id for prompt in loaded.eligible("papa", "truth", group=True, adult=False)] == ["papa_truth_901"]
    assert [prompt.id for prompt in loaded.eligible("papa", "truth", group=False, adult=False)] == ["papa_truth_901", "papa_truth_905"]
    pool = loaded.eligible("papa", "truth", group=False, adult=False)
    chosen = tod_selection.choose(pool, {}, ["papa_truth_901"], [], Random(2))
    assert chosen.id == "papa_truth_905", "a prompt shown in this match isn't asked again"


@pytest.mark.parametrize("preference, text", [("english", "What is the funniest thing about you?"),
                                              ("hindi", "Tumhari sabse funny baat kya hai?"),
                                              ("hinglish", "Tumhari sabse funny baat kya hai?")])
def test_a_bank_challenge_is_saved_in_one_language_with_its_id(monkeypatch, preference, text):
    # Since Phase 5A the match's content language picks the wording; before, play always read the original.
    monkeypatch.setattr(tod_bank, "load", lambda: tod_bank.read([tod(), tod_legacy()]))
    state = tod_rules.new_state(["papa"], preference, 1_000)
    state["cycle"] = [tod_rules.USER]
    state = tod_rules.play(state, tod_rules.Spin(), tod_rules.Context(now=5_000, rng=Random(1)))
    state = tod_rules.play(state, tod_rules.Choose("truth"), tod_rules.Context(now=5_000, rng=Random(1)))
    challenge = state["events"][-1]
    assert challenge["prompt"] == "papa_truth_901" and challenge["text"] == text
    assert json.loads(json.dumps(state)) == state and '"en":' not in json.dumps(state)


# --- Quiz Battle ----------------------------------------------------------------------------------------

TEXT = "Which planet is known as the Red Planet?"
TEXT_HI = "Kaunsa planet Red Planet kehlaata hai?"
CHOICES = [("Venus", "Shukra"), ("Mars", "Mangal"), ("Jupiter", "Brihaspati"), ("None of these", "Inme se koi nahi")]


def legacy_question(**changes):
    base = {"question": TEXT, "category": "brain-teasers", "answer": "Mars", "choices": [en for en, _ in CHOICES]}
    return {**base, **changes}


def bilingual_question(language="english", **changes):
    own = TEXT if language == "english" else TEXT_HI
    base = {"id": question_id("brain-teasers", own), "category": "brain-teasers", "language": language,
            "question": {"en": TEXT, "hinglish": TEXT_HI}, "answer": {"en": "Mars", "hinglish": "Mangal"},
            "choices": [{"en": en, "hinglish": hi} for en, hi in CHOICES]}
    return {**base, **changes}


def quiz_from(tmp_path, records, review=()):
    """A bank read from brain-teasers records in a fresh folder; other categories empty."""
    for category in CATEGORIES:
        rows = records if category == "brain-teasers" else []
        (tmp_path / f"{category}.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    path = tmp_path / "review.json"
    path.write_text(json.dumps({"exclude": [{"id": qid, "reason": "test"} for qid in review]}), encoding="utf-8")
    return quiz_bank.load(tmp_path, path)


def codes(loaded):
    return [(problem.index, problem.code) for problem in loaded.problems]


def test_a_bilingual_question_keeps_the_id_of_its_original_wording(tmp_path):
    before = quiz_from(tmp_path, [legacy_question()]).questions[0]
    after = quiz_from(tmp_path, [bilingual_question()]).questions[0]
    assert after.id == before.id == question_id("brain-teasers", TEXT)
    assert (after.text, after.answer, after.choices, after.last) == (before.text, before.answer, before.choices, before.last)
    assert after.group == before.group and after.topic == before.topic
    assert after.language == "english" and after.languages == ("english", "hinglish")
    hinglish = after.in_language("hinglish")
    assert (hinglish.id, hinglish.text, hinglish.answer) == (before.id, TEXT_HI, "Mangal")
    assert hinglish.choices == ("Shukra", "Mangal", "Brihaspati", "Inme se koi nahi")
    assert hinglish.last == ("Inme se koi nahi",), "a choice about the whole set stays last in every language"


def test_a_hinglish_first_record_takes_the_id_of_its_hinglish_wording(tmp_path):
    question = quiz_from(tmp_path, [bilingual_question("hinglish")]).questions[0]
    assert question.id == question_id("brain-teasers", TEXT_HI) and question.text == TEXT_HI
    assert question.in_language("english").text == TEXT


@pytest.mark.parametrize("changes, code", [
    ({"id": question_id("brain-teasers", TEXT_HI)}, "id_mismatch"),
    ({"id": "q0000000000000000"}, "id_mismatch"),
    ({"id": None}, "id_mismatch"),
    ({"language": "hindi"}, "unknown_language"),
    ({"language": None}, "unknown_language"),
    ({"choices": [{"en": en, "hinglish": hi} for en, hi in CHOICES[:3]]}, "bad_choices"),
    ({"choices": "Mars"}, "bad_choices"),
    ({"answer": "Mars"}, "partly_translated"),
    ({"choices": [{"en": en, "hinglish": hi} for en, hi in CHOICES[:3]] + ["None of these"]}, "partly_translated"),
    ({"question": {"en": TEXT}}, "bad_translation"),
    ({"choices": [{"en": "Venus", "hinglish": "Shukra"}, {"en": "Mars", "hinglish": ""},
                  *({"en": en, "hinglish": hi} for en, hi in CHOICES[2:])]}, "bad_translation"),
    ({"answer": {"en": "Mars", "hinglish": "Shukra"}}, "answer_mismatch"),
    ({"answer": {"en": "Mars", "hinglish": "Pluto"}}, "answer_not_in_choices"),
    ({"choices": [{"en": "Venus", "hinglish": "Mangal"}, *({"en": en, "hinglish": hi} for en, hi in CHOICES[1:])]},
     "duplicate_choices"),
    ({"choices": [*({"en": en, "hinglish": hi} for en, hi in CHOICES[:3]), {"en": "Both A and B", "hinglish": "Dono"}]},
     "order_sensitive"),
])
def test_bad_bilingual_questions_are_left_out_and_named(tmp_path, changes, code):
    loaded = quiz_from(tmp_path, [bilingual_question(**changes), legacy_question(question="What is two plus two?",
                                                                               answer="4", choices=["3", "4"])])
    assert codes(loaded) == [(0, code)]
    assert [question.text for question in loaded.questions] == ["What is two plus two?"]


def test_a_bilingual_question_needs_its_id(tmp_path):
    record = bilingual_question()
    del record["id"]
    assert codes(quiz_from(tmp_path, [record])) == [(0, "missing_id")]


def test_an_unlabelled_question_is_given_no_language(tmp_path):
    """English or Hinglish, a record that doesn't say is never called either by the loader."""
    for record in (legacy_question(), legacy_question(question=TEXT_HI, answer="Mangal", choices=[hi for _, hi in CHOICES])):
        question = quiz_from(tmp_path, [record]).questions[0]
        assert question.language is None and question.wordings == () and question.languages == ()
        assert question.in_language("english") is question and question.in_language("hinglish") is question


def test_an_old_record_may_carry_its_id_and_language_but_they_must_be_right(tmp_path):
    qid = question_id("brain-teasers", TEXT)
    assert quiz_from(tmp_path, [legacy_question(id=qid, language="english")]).questions[0].language == "english"
    assert codes(quiz_from(tmp_path, [legacy_question(id="q1234")])) == [(0, "id_mismatch")]
    assert codes(quiz_from(tmp_path, [legacy_question(language="hindi")])) == [(0, "unknown_language")]


def test_a_review_exclusion_holds_in_every_language(tmp_path):
    qid = question_id("brain-teasers", TEXT)
    for record in (legacy_question(), bilingual_question()):
        loaded = quiz_from(tmp_path, [record], review=[qid])
        assert loaded.questions == () and codes(loaded) == [(0, "excluded_in_review")]


def test_a_translated_copy_is_kept_over_an_untranslated_one(tmp_path):
    for records in ([legacy_question(), bilingual_question()], [bilingual_question(), legacy_question()]):
        loaded = quiz_from(tmp_path, records)
        assert len(loaded.questions) == 1 and loaded.questions[0].languages == ("english", "hinglish")
        assert [code for _, code in codes(loaded)] == ["duplicate"]


def test_copies_whose_translations_disagree_are_all_dropped(tmp_path):
    other = bilingual_question(question={"en": TEXT, "hinglish": "Laal grah kaunsa hai?"})
    loaded = quiz_from(tmp_path, [bilingual_question(), other])
    assert loaded.questions == () and codes(loaded) == [(0, "conflicting_duplicate"), (1, "conflicting_duplicate")]
    agreeing = quiz_from(tmp_path, [bilingual_question(), bilingual_question()])
    assert len(agreeing.questions) == 1 and codes(agreeing) == [(1, "duplicate")]


def test_the_version_of_an_untranslated_bank_is_computed_as_before(tmp_path):
    loaded = quiz_from(tmp_path, [legacy_question()])
    question = loaded.questions[0]
    old = hashlib.sha256(json.dumps([question.id, question.category, question.text, question.answer, question.choices],
                                    ensure_ascii=False).encode()).hexdigest()[:12]
    assert loaded.version == "b" + old
    translated = quiz_from(tmp_path, [bilingual_question()])
    assert translated.version != loaded.version and translated.questions[0].id == question.id


@pytest.mark.parametrize("seed", range(6))
def test_the_right_answer_has_the_same_letter_in_both_languages(tmp_path, seed):
    question = quiz_from(tmp_path, [bilingual_question()]).questions[0]
    english, english_answer = quiz_rules.shuffled(question, Random(seed))
    hinglish, hinglish_answer = quiz_rules.shuffled(question.in_language("hinglish"), Random(seed))
    assert english_answer == hinglish_answer
    pairs = dict(CHOICES)
    assert [pairs[option["text"]] for option in english] == [option["text"] for option in hinglish]
    assert english[-1]["text"] == "None of these" and hinglish[-1]["text"] == "Inme se koi nahi"


def test_a_match_is_scored_on_letters_and_saved_in_one_language(tmp_path):
    question = quiz_from(tmp_path, [bilingual_question()]).questions[0]
    state = quiz_rules.new_state([question], "brain-teasers", ["aarav"], "btest", Random(4))
    saved = json.loads(json.dumps(state))
    assert saved == state and '"en":' not in json.dumps(state)
    item = state["questions"][0]
    assert item["id"] == question_id("brain-teasers", TEXT) and item["text"] == TEXT
    assert item["seconds"] == quiz_rules.seconds_for(TEXT)
    assert next(option["text"] for option in item["options"] if option["id"] == item["answer"]) == "Mars"
    shown = quiz_rules.show_next(saved, 10_000, Random(4))
    answered = quiz_rules.answer(shown, 0, item["answer"], 11_000, Random(4))
    closed, facts = quiz_rules.close(answered, 11_000)
    assert 0 in facts["right"] and closed["scores"][0]["right"] == 1


def test_a_whole_bank_given_both_languages_keeps_every_id_review_and_count(tmp_path):
    """What the Phase 5D migration had to preserve. The shipped files, read back as their original wording
    alone, are the untranslated bank they replaced (its version included). The bilingual bank keeps every
    ID in order, the review exclusions and duplicates, and every field; the other language keeps each
    whole-set choice where it was."""
    for category in CATEGORIES:
        rows = json.loads((QUESTION_DIR / f"{category}.json").read_text(encoding="utf-8"))
        language = "english" if category == "brain-teasers" else "hinglish"
        own = "en" if language == "english" else "hinglish"
        assert all(row["language"] == language and row["id"] == question_id(category, row["question"][own])
                   for row in rows)
        rows = [{"question": row["question"][own], "category": row["category"], "answer": row["answer"][own],
                 "choices": [choice[own] for choice in row["choices"]]} for row in rows]
        (tmp_path / f"{category}.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    before, after = quiz_bank.load(tmp_path, REVIEW_FILE), quiz_bank.load()
    assert before.version == "b8b12beeac56c" and after.version != before.version
    assert (after.read, len(after.questions)) == (before.read, len(before.questions)) == (1_207, 1_172)
    assert [question.id for question in after.questions] == [question.id for question in before.questions]
    assert [(problem.file, problem.index, problem.code, problem.question) for problem in after.problems] == \
        [(problem.file, problem.index, problem.code, problem.question) for problem in before.problems]
    for old, new in zip(before.questions, after.questions):
        assert (new.text, new.answer, new.choices, new.group, new.topic, new.last) == \
            (old.text, old.answer, old.choices, old.group, old.topic, old.last)
        other = new.in_language("english" if new.language == "hinglish" else "hinglish")
        assert [other.choices.index(choice) for choice in other.last] == [old.choices.index(choice) for choice in old.last]
        assert other.choices.index(other.answer) == old.choices.index(old.answer)


# --- 20 Questions ----------------------------------------------------------------------------------------

def mystery(**changes):
    base = {"id": "tq_animals_901", "answer": "Elephant", "aliases": ["haathi", "hathi", "हाथी"], "category": "animals",
            "attributes": {"animal": True}, "group_safe": True, "adults_only": False,
            "display_answer": {"en": "Elephant", "hinglish": "Haathi"}}
    return {**base, **changes}


def test_a_display_name_is_one_of_the_mysterys_own_names():
    loaded = tq_bank.read([mystery()])
    found = loaded.mysteries[0]
    assert loaded.rejected == () and found.answer == "Elephant"
    assert found.display_name("english") == "Elephant" and found.display_name("hinglish") == "Haathi"
    assert found.display_name(content_language("hindi")) == "Haathi"
    with pytest.raises(ValueError):
        found.display_name("hindi")
    without = {key: value for key, value in mystery().items() if key != "display_answer"}
    assert found.names == tq_bank.read([without]).mysteries[0].names, "a display name adds no name"


@pytest.mark.parametrize("shown, reason", [
    ({"en": "Elephant", "hinglish": "Gajraj"}, "display_answer must be the answer or an alias"),
    ({"en": "Tiger", "hinglish": "Haathi"}, "display_answer must be the answer or an alias"),
    ("Elephant", "display_answer must give en and hinglish names"),
    ({"en": "Elephant"}, "display_answer must give en and hinglish names"),
    ({"en": "Elephant", "hinglish": ""}, "display_answer must give en and hinglish names"),
])
def test_a_display_name_that_isnt_a_name_is_refused(shown, reason):
    assert tq_bank.read([mystery(display_answer=shown)]).rejected == (("tq_animals_901", reason),)


@pytest.mark.parametrize("guess", ["Elephant", "Is it an elephant?", "haathi", "Haathi", "हाथी", "elephants"])
def test_a_guess_in_any_language_finds_the_same_mystery(guess):
    loaded = tq_bank.read([mystery(), mystery(id="tq_animals_902", answer="Tiger", aliases=["sher", "बाघ"],
                                              display_answer={"en": "Tiger", "hinglish": "Sher"})])
    assert loaded.named(guess).id == "tq_animals_901"


def test_the_shipped_hindi_script_aliases_still_find_their_mystery():
    loaded = tq_bank.load()
    hindi = [(mystery, alias) for mystery in loaded.mysteries for alias in mystery.aliases
             if any("ऀ" <= letter <= "ॿ" for letter in alias)]
    assert hindi and all(loaded.named(alias).id == mystery.id for mystery, alias in hindi)


def test_a_secret_is_saved_without_its_display_names():
    found = tq_bank.read([mystery()]).mysteries[0]
    saved = tq_rules.bank_record(found)
    assert set(saved) == {"source", "id", "answer", "aliases", "also", "category"}
    assert saved["answer"] == "Elephant" and "display" not in json.dumps(saved)
