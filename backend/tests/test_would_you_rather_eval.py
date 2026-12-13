"""Offline run of the Would You Rather decision cases (eval/would_you_rather.py) through the real graph with a
scripted model. No provider calls; live runs are opt-in with --live. The script's choices are fixed, so this
checks the cases and the report, never the quality of a choice."""
import pytest

from app.games.would_you_rather import bank
from app.personas.registry import CHARACTERS
from eval.would_you_rather import CASES, bank_question, graph_writer, run_case, summarize
from tests.conftest import turn_message

# Distinct, ungendered lines the local checks accept.
LINES = ["Sach bolun toh yeh wala zyada sahi lagta hai mujhe.", "Mera dil isi taraf jaata hai, seedhi baat.",
         "Yeh choice aasaan nahi thi, par main isi pe tikunga.", "Isme zyada sukoon hai, isliye yahi.",
         "Thoda risky hai, par mujhe yahi pasand aaya.", "Socha toh yahi zyada samajhdaari wala laga."]


class Script:
    """Picks `pick` every time, so a position bias is easy to see in the summary."""

    def __init__(self, pick="A"):
        self.pick, self.prompts = pick, []

    def invoke(self, messages):
        prompt = messages[0].content
        key = next(key for key, character in CHARACTERS.items() if f"You are {character.name}, " in prompt)
        choosing = "selected_option" in prompt
        self.prompts.append((key, choosing, prompt))
        return turn_message(LINES[(len(self.prompts) - 1) % len(LINES)], intent="casual", emotion="neutral",
                            language="hinglish", intensity=.2, selected_option=self.pick if choosing else None)


@pytest.fixture
def script(fake_models):
    script = Script()
    fake_models["chat"].invoke.side_effect = script.invoke
    return script


def test_the_cases_cover_every_companion_and_romance_only_with_partners():
    assert {key for case in CASES for key in case.companions} == set(CHARACTERS)
    for case in CASES:
        if case.category == "love_romance":
            assert {CHARACTERS[key].category_key for key in case.companions} == {"partner"}
    assert all(bank_question(case).category == case.category for case in CASES if case.category)


@pytest.mark.parametrize("swapped", [False, True], ids=["as-listed", "swapped"])
@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_every_companion_chooses_once_and_every_check_passes(case, swapped, script):
    lines = run_case(case, graph_writer(), swapped)
    chose = [line["speaker"] for line in lines if line["kind"] == "choice"]
    expected = [case.asked.to] if case.asked and case.asked.to != "everyone" else list(case.companions)
    assert sorted(chose) == sorted(expected)
    assert [key for key, choosing, _ in script.prompts if choosing] == chose, "one request each, nothing more"
    for line in lines:
        assert all(line["checks"].values()), line


def test_both_orders_show_a_choice_that_follows_the_letter(script):
    lines = [line for case in CASES for swapped in (False, True) for line in run_case(case, graph_writer(), swapped)]
    summary = summarize(lines)
    assert summary["pairs"] == summary["choices"] // 2 and summary["same_letter_both_orders"] == summary["pairs"]
    assert summary["same_option_both_orders"] == 0 and set(summary["first_option_rate"].values()) == {1.0}


def test_maa_reacts_to_what_papa_chose_on_the_users_own_question(script):
    lines = run_case(next(case for case in CASES if case.id == "ask-papa"), graph_writer())
    (papa, choosing, _), (maa, _, prompt) = script.prompts
    assert (papa, choosing, maa) == ("papa", True, "maa") and [line["kind"] for line in lines] == ["choice", "reaction"]
    assert LINES[0] in prompt and 'Papa chose A ("Cook for her every Sunday")' in prompt


def test_each_trade_off_is_asked_on_its_own_terms(script):
    for case_id in ("trade-off-far", "trade-off-short"):
        run_case(next(case for case in CASES if case.id == case_id), graph_writer())
    far, short = [prompt for _, choosing, prompt in script.prompts if choosing][::2]
    assert "30% more" in far and "twice as much for one year" in short and "30% more" not in short


def test_a_bank_case_keeps_the_question_it_was_given(script):
    case = next(case for case in CASES if case.id == "family")
    found = bank_question(case)
    run_case(case, graph_writer(), swapped=True)
    prompt = next(prompt for _, choosing, prompt in script.prompts if choosing)
    assert found.question in prompt and f'A: "{found.option_b}"; B: "{found.option_a}"' in prompt
    assert found.persona in (*case.companions, bank.UNIVERSAL)
