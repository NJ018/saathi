"""What companions say during Quiz Battle: coverage, wording, matching moments, and staying quiet."""
import re
from random import Random

import pytest

from app.games.base import Outcome
from app.games.quiz import commentary
from app.games.quiz.engine import QuizBattle, Step
from app.games.reactions import LANGUAGES, MAJOR, react
from app.personas.registry import CHARACTERS

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
TABLE = {1: "aarav", 2: "maa"}
PLAYING = Outcome(False)
QUIET = {"last": {"version": 1}}
TWO_LINES = {"quiz_both_right", "quiz_user_only", "quiz_me_only", "quiz_both_wrong"}
# Verb endings that would give the user a gender, in a sentence addressed to them.
GENDERED = {"hinglish": re.compile(r"\b(?:gaye|gayi|the|thi|rahe|rahi|sakte|sakti|aaye|aayi|hue|hui)\b", re.I),
            "hindi": re.compile(r"(?:^|\s)(?:गए|गई|थे|थी|रहे|रही|सकते|सकती|आए|आई)(?=[\s।!?,]|$)")}
YOU = {"hinglish": re.compile(r"\b(?:tum|aap)\b", re.I), "hindi": re.compile(r"(?:^|\s)(?:तुम|आप)(?=\s)")}


def closed(right=(), wrong=(), missed=(), before=(0, 1, 2), after=None, question=4, category="movie", streak=0,
           was_behind=0, last=False):
    facts = {"type": "closed", "question": question, "category": category, "right": list(right),
             "wrong": list(wrong), "missed": list(missed), "before": list(before),
             "after": list(after if after is not None else before), "streak": streak, "was_behind": was_behind,
             "last": last}
    return Step({}, None, 2, frozenset({"closed"}), {"type": "answer"}, facts)


def choose(*steps, outcome=PLAYING, record=QUIET, version=20, seed=1, companions=TABLE):
    return commentary.choose(list(steps), companions, outcome, record, version, Random(seed))


# --- Lines -------------------------------------------------------------------------------------

@pytest.mark.parametrize("character", list(CHARACTERS))
def test_every_character_has_lines_for_every_quiz_moment(character):
    assert set(commentary.LINES[character]) == set(commentary.EVENTS)
    for event, banks in commentary.LINES[character].items():
        assert set(banks) == set(LANGUAGES)
        for language, options in banks.items():
            assert len(options) == (2 if event in TWO_LINES else 1), (event, language)
            assert len(set(options)) == len(options)
            for line in options:
                assert line.strip() and len(line) <= 120, line
                assert bool(DEVANAGARI.search(line)) is (language == "hindi"), line
                assert ("{child}" in line) <= (character in ("papa", "maa")), line


@pytest.mark.parametrize("character", list(CHARACTERS))
def test_no_line_gives_the_user_a_gender(character):
    for banks in commentary.LINES[character].values():
        for language in ("hinglish", "hindi"):
            for line in banks[language]:
                for sentence in re.split(r"[.!?।…]+", line):
                    if YOU[language].search(sentence):
                        assert not GENDERED[language].search(sentence), line


def test_lines_differ_between_characters():
    for event in commentary.EVENTS:
        english = [commentary.LINES[key][event]["english"] for key in CHARACTERS]
        assert len(set(english)) == len(english), event


def test_kabir_says_aap_and_never_tum():
    for banks in commentary.LINES["kabir"].values():
        for line in banks["hinglish"]:
            assert not re.search(r"\btum", line, re.I), line


def test_streaks_comebacks_and_lead_changes_always_get_through():
    assert {"quiz_streak", "quiz_comeback", "quiz_user_lead", "quiz_ahead"} <= MAJOR


# --- Choosing a moment ------------------------------------------------------------------------

def test_nothing_is_said_while_a_question_is_open():
    opened = Step({}, {"type": "next"}, 0, frozenset(), {"type": "next", "question": 3})
    answered = Step({}, {"type": "answer"}, 0, frozenset(), {"type": "answer", "question": 3, "option": "a"})
    assert choose(opened) == (None, None, None) and choose(answered) == (None, None, None)


@pytest.mark.parametrize("streak", [3, 5, 10])
def test_a_streak_is_always_mentioned(streak):
    speaker, event, index = choose(closed(right=[0], wrong=[1, 2], streak=streak), record={"last": {"version": 19}})
    assert event == "quiz_streak" and speaker in TABLE.values() and index == 0


def test_a_streak_of_four_is_not_a_milestone():
    for seed in range(20):
        assert choose(closed(right=[0], wrong=[1, 2], streak=4), seed=seed)[1] != "quiz_streak"


def test_catching_up_from_far_behind_is_a_comeback():
    step = closed(right=[0], wrong=[1, 2], before=[1], after=[0, 1], was_behind=300)
    assert choose(step)[1] == "quiz_comeback"
    assert choose(closed(right=[0], wrong=[1, 2], before=[1], after=[0, 1], was_behind=100))[1] != "quiz_comeback"


def test_taking_the_lead_is_mentioned_by_someone_who_lost_it():
    for seed in range(10):
        speaker, event, _ = choose(closed(right=[0], wrong=[1, 2], before=[0, 2], after=[0]), seed=seed)
        assert (speaker, event) == ("maa", "quiz_user_lead")


def test_a_companion_going_ahead_says_so():
    speaker, event, _ = choose(closed(right=[1], wrong=[0, 2], before=[0, 1], after=[1]))
    assert (speaker, event) == ("aarav", "quiz_ahead")


def test_the_lead_changing_on_the_first_two_questions_is_not_news():
    for question in (0, 1):
        event = choose(closed(right=[0], wrong=[1, 2], before=[0, 1, 2], after=[0], question=question))[1]
        assert event not in ("quiz_user_lead", "quiz_ahead")


def test_ordinary_results_wait_for_a_quiet_table():
    busy = {"last": {"version": 18}}
    assert all(choose(closed(right=[0, 1], wrong=[2]), record=busy, seed=seed) == (None, None, None)
               for seed in range(20))
    spoken = {choose(closed(right=[0, 1], wrong=[2]), seed=seed)[1] for seed in range(40)}
    assert spoken - {None} and None in spoken, "about half the time"


@pytest.mark.parametrize("right, wrong, speaker_seat, event", [
    ([0, 1], [], 1, "quiz_both_right"), ([0], [1], 1, "quiz_user_only"), ([1], [0], 1, "quiz_me_only"),
    ([], [0, 1], 1, "quiz_both_wrong")])
def test_an_ordinary_result_compares_the_speaker_with_the_user(right, wrong, speaker_seat, event):
    said = {choose(closed(right=right, wrong=wrong, category="object-guess"), seed=seed, companions={1: "aarav"})
            for seed in range(40)}
    assert ("aarav", event, 0) in said and said <= {("aarav", event, 0), (None, None, None)}


def test_categories_add_their_own_remarks_when_the_user_is_right():
    for category, event in (("brain-teasers", "quiz_trick"), ("movie-clue", "quiz_movie"), ("nostalgia", "quiz_childhood")):
        said = {choose(closed(right=[0], wrong=[1, 2], category=category), seed=seed)[1] for seed in range(30)}
        assert event in said, category
        said = {choose(closed(right=[1], wrong=[0, 2], category=category), seed=seed)[1] for seed in range(30)}
        assert event not in said, category


def test_a_question_nobody_got_is_noticed_at_a_full_table():
    said = {choose(closed(wrong=[0, 1], missed=[2]), seed=seed)[1] for seed in range(30)}
    assert "quiz_stumped" in said
    alone = {choose(closed(wrong=[0, 1]), companions={1: "aarav"}, seed=seed)[1] for seed in range(30)}
    assert "quiz_stumped" not in alone


def test_the_same_remark_is_not_repeated_straight_away():
    record = {"last": {"version": 1}, "recent": ["aarav.quiz_me_only.english.0"]}
    for seed in range(30):
        assert choose(closed(right=[1], wrong=[0]), record=record, companions={1: "aarav"}, seed=seed)[1] is None


@pytest.mark.parametrize("before, after, speakers, event", [
    ([0], [0], {"aarav", "maa"}, "human_won"),
    ([0, 2], [0, 2], {"maa"}, "draw"),
    ([1], [1], {"aarav"}, "companion_won"),
    ([1, 2], [1, 2], {"aarav", "maa"}, "companion_won"),
])
def test_the_last_question_ends_with_the_shared_result_lines(before, after, speakers, event):
    said = {choose(closed(right=[0], before=before, after=after, last=True), outcome=Outcome(True), seed=seed)
            for seed in range(20)}
    assert {item[1] for item in said} == {event} and {item[0] for item in said} <= speakers


def test_a_whole_match_is_mostly_quiet():
    engine, rng = QuizBattle(), Random(5)
    record, lines, version = {"last": {"version": 1}}, 0, 1
    state = engine.setup([], {"category": "mixed", "length": 20}, ["aarav", "maa"], rng)
    now = 1_800_000_000_000
    for _ in range(20):
        state = engine.play_at(state, {"type": "next"}, now, rng)[-1].state
        version += 1
        now += 5000
        steps = engine.play_at(state, {"type": "answer", "option": "a"}, now, rng)
        steps = steps if len(steps) > 1 else [*steps, *engine.settle(steps[-1].state, now + 10_000)]
        state, version = steps[-1].state, version + 1
        speaker, event, _ = engine.reaction(steps, TABLE, engine.outcome(state), record, version, rng)
        if event:
            reaction, record = react(speaker, event, "english", record, version, rng)
            lines += bool(reaction)
        now += 20_000
    assert state["phase"] == "over" and 3 <= lines <= 14
