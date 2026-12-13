"""Offline run of the Truth or Dare interaction cases (eval/truth_or_dare.py) through the real graph with a
scripted model. No provider calls; live runs are opt-in with --live."""
from pathlib import Path

import pytest

from app.personas.registry import CHARACTERS
from eval.truth_or_dare import CASES, graph_writer, run_case
from tests.conftest import turn_message

# Distinct, ungendered Hinglish lines the local checks accept.
LINES = ["Haha, yeh sawaal toh seedha dil pe laga yaar.", "Achha ji, ab toh jawab dena hi padega.",
         "Arre waah, yeh baat toh sabko yaad rahegi.", "Theek hai, par agli baari meri hai, yaad rakhna.",
         "Sach bolun toh yeh round mazedaar ho gaya.", "Bas karo, ab toh hasi rukne wali nahi hai."]
ILLUSTRATIVE = ["Kiara ko tere saath masti karna pasand hai", "meri taraf se interview dena kab shuru",
                "Ananya Didi ka sense of humour kaafi achha hai", "Abhi tak toh bade hero ban rahe the",
                "lagta hai ab tum bhi meri tarah buddhi", "Bade aaye umar bataane waale",
                "agli baar mere liye thoda aasaan dare"]


class Script:
    def __init__(self):
        self.prompts: list[tuple[str, str]] = []

    def invoke(self, messages):
        prompt = messages[0].content
        key = next(key for key, character in CHARACTERS.items() if f"You are {character.name}, " in prompt)
        self.prompts.append((key, prompt))
        return turn_message(LINES[(len(self.prompts) - 1) % len(LINES)], intent="casual", emotion="neutral",
                            language="hinglish", intensity=.2)


@pytest.fixture
def script(fake_models):
    script = Script()
    fake_models["chat"].invoke.side_effect = script.invoke
    return script


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_every_case_speaks_in_order_and_passes_its_checks(case, script):
    lines = run_case(case, graph_writer())
    assert [line["speaker"] for line in lines] == list(case.speakers)
    for line in lines:
        assert all(line["checks"].values()), line


def test_maa_reads_what_papa_actually_said(script):
    run_case(next(case for case in CASES if case.id == "papa-maa"), graph_writer())
    (papa, _), (maa, prompt) = script.prompts[0], script.prompts[1]
    assert (papa, maa) == ("papa", "maa") and LINES[0] in prompt and "With Papa" in prompt


def test_the_callback_case_shows_the_nickname_as_game_talk(script):
    run_case(next(case for case in CASES if case.id == "nickname-callback"), graph_writer())
    key, prompt = script.prompts[0]
    assert key == "aarav" and "Chai Commissioner" in prompt and "never treat them as facts" in prompt


def test_the_specs_illustrative_lines_are_nowhere_in_the_app():
    source = "\n".join(path.read_text(encoding="utf-8") for path in Path("app").rglob("*.py"))
    assert not [line for line in ILLUSTRATIVE if line in source]
