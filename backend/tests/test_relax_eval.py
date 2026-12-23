"""Offline run of the Relax Together cases (eval/relax.py) through the real API with scripted models. No
provider calls; live runs are opt-in with --live. The scripts write a valid story in the language asked for
and a short reply in the user's script, so these tests check the cases, the request counts and the report,
not how a real model writes."""
import json
import re
import sys

import pytest

from app import llm
from eval import relax as evaluation
from eval.relax import CASES, STORY_CASES, TALK_CASES, room_for_every_story, run_case, summarize
from tests.conftest import turn_message

SENTENCES = {
    "english": "The little boat rocked gently on the calm water while the stars came out one by one over the sleeping hills.",
    "hinglish": "Chhoti naav shaant paani par dheere dheere jhoolti rahi aur soti pahadiyon ke upar ek ek karke taare nikal aaye.",
    "hindi": "छोटी नाव शांत पानी पर धीरे धीरे झूलती रही और सोती पहाड़ियों के ऊपर एक एक करके तारे निकल आए।",
}
TITLES = {"english": "The Boat and the Stars", "hinglish": "Taaron ki Naav", "hindi": "तारों की नाव"}


def language_of(note: str) -> str:
    return "hindi" if "Devanagari script only" in note else "hinglish" if "Roman Hinglish" in note else "english"


class Writer:
    """Writes a story of the asked length in the asked language, and remembers each request."""

    def __init__(self):
        self.asked = []

    async def ainvoke(self, messages):
        from langchain_core.messages import AIMessage
        request = json.loads(messages[1].content)
        self.asked.append(request)
        llm._count_request(None)
        language = language_of(request["language"])
        low, high = map(int, request["words"].split(" to "))
        sentence = SENTENCES[language]
        count = round((low + high) / 2 / len(sentence.split()))
        paragraphs = [" ".join([sentence] * 3) for _ in range(count // 3)]
        story = json.dumps({"title": TITLES[language], "paragraphs": paragraphs}, ensure_ascii=False)
        return AIMessage(story, usage_metadata={"input_tokens": 700, "output_tokens": 900, "total_tokens": 1600})


class Reviewer:
    def __init__(self, verdict="ACCEPT"):
        self.verdict, self.read = verdict, []

    async def ainvoke(self, messages):
        from langchain_core.messages import AIMessage
        self.read.append(json.loads(messages[1].content))
        llm._count_request(None)
        return AIMessage(self.verdict, usage_metadata={"input_tokens": 1200, "output_tokens": 5, "total_tokens": 1205})


@pytest.fixture
def scripted(monkeypatch, fake_models):
    writer, reviewer = Writer(), Reviewer()
    monkeypatch.setattr(llm, "story_model", lambda: writer)
    monkeypatch.setattr(llm, "story_guard_model", lambda: reviewer)

    def reply(messages):
        latest = messages[-1].content
        if re.search(r"[\u0900-\u097F]", latest):
            return turn_message("मैं यहीं हूँ। जितनी देर चाहो, चुपचाप बैठ सकते हैं।", language="hindi")
        return turn_message("I'm right here. We can sit quietly for as long as you like.")

    fake_models["chat"].invoke.side_effect = reply
    return {"writer": writer, "reviewer": reviewer, **fake_models}


@pytest.mark.parametrize("item", CASES, ids=[item.id for item in CASES])
def test_every_case_passes_its_checks_with_the_expected_requests(item, local_client, scripted):
    with local_client(evaluation.EVAL_USER) as client:
        record = run_case(item, client)
    assert all(record["checks"].values()), record
    if record["kind"] == "story":
        assert record["result"] == "accepted" and record["outcome"] == "accepted"
        assert record["provider_requests"] == 2, "a writer and a reviewer"
        assert record["tokens"]["total"] == 1600 + 1205
    else:
        assert record["provider_calls"] == (0 if item.crisis else 1), record
        assert record["provider_requests"] == 0, "a scripted model sends nothing"


def test_the_writer_gets_only_fixed_choices_and_the_reviewer_reads_the_whole_story(local_client, scripted):
    case = next(item for item in STORY_CASES if item.companion == "papa")
    with local_client(evaluation.EVAL_USER) as client:
        record = run_case(case, client)
    [asked] = scripted["writer"].asked
    assert set(asked) == {"theme", "words", "language", "storyteller"}
    assert "Papa" in asked["storyteller"] and asked["words"] == "400 to 650"
    [read] = scripted["reviewer"].read
    assert read["paragraphs"] == record["paragraphs"] and read["title"] == record["title"] == TITLES["hindi"]


def test_a_declined_story_is_reported_without_any_text(local_client, scripted):
    scripted["reviewer"].verdict = "REJECT: too exciting"
    with local_client(evaluation.EVAL_USER) as client:
        record = run_case(STORY_CASES[0], client)
    assert record["result"] == "rejected" and record["outcome"] == "rejected"
    assert record["title"] is None and record["paragraphs"] is None and "curated" in record["detail"]
    assert record["checks"] == {"answered": True, "at_most_three_requests": True}


def test_the_whole_run_fits_on_one_scratch_account_and_sums_up(local_client, scripted):
    with room_for_every_story(), local_client(evaluation.EVAL_USER) as client:
        records = [run_case(item, client) for item in CASES]
    summary = summarize(records)
    assert summary["failed_checks"] == {}
    assert summary["stories"] == {"accepted": len(STORY_CASES), "outcomes": {"accepted": len(STORY_CASES)},
                                  "requests": 2 * len(STORY_CASES), "tokens": 2805 * len(STORY_CASES)}
    assert summary["companion_turns"]["answered"] == len(TALK_CASES)
    assert summary["companion_turns"]["model_calls"] == len(TALK_CASES) - 1, "the crisis needs no model"
    from app.config import settings
    assert settings.relax_story_daily_limit == 5, "the allowance is back to normal after the run"


def test_without_the_raised_allowance_the_sixth_story_is_refused(local_client, scripted):
    with local_client(evaluation.EVAL_USER) as client:
        records = [run_case(item, client) for item in STORY_CASES[:6]]
    assert [record["status"] for record in records] == [200] * 5 + [429]
    assert records[-1]["checks"]["answered"] is False


@pytest.mark.parametrize("argv, wanted", [(["relax"], "--live"), (["relax", "--live"], "--ledger")])
def test_a_live_run_needs_the_flag_and_a_ledger(argv, wanted, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit):
        evaluation.main()
    assert wanted in capsys.readouterr().err
