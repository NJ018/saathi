"""Offline run of the Group Chats cases (eval/group_chats.py) through the real API and graph with a scripted
model. No provider calls; live runs are opt-in with --live. The script answers whoever the prompt offers, so
these tests check the cases, routing and the report, not how a real model writes."""
import json
import re
import sys

import pytest
from langchain_core.messages import AIMessage

from eval import group_chats
from eval.group_chats import CASES, run_case, summarize

OFFER = re.compile(r"Who may answer this message: (\{.*?\})\. ")
LATIN = ["That sounds like a long one, come sit for a bit.", "Tell me more, what happened after that?",
         "Honestly, that deserves a proper cup of chai.", "Small wins count too, and this is one.",
         "We can figure this out together, step by step.", "Okay, now I really want to hear the whole story.",
         "That made me smile more than it should have.", "Try ten minutes a day and keep it easy.",
         "The learning one sounds like it will pay off later.", "Moving cities is big, so list what matters most first.",
         "Go to bed now, it is late and tomorrow is long.", "Saturday plan is still on, everyone is coming.",
         "Breathe slowly, one subject at a time is enough.", "That gift idea is a good one, keep it secret.",
         "Paneer and rice would make Sunday feel special.", "Movie sounds perfect, pick something funny."]
HINDI = ["वाह, पहली बार में ही खाना बना लिया, यह तो कमाल है!", "कौन सी चीज़ बनाई आज, बताओ तो सही?",
         "नमक ज़्यादा हो तो थोड़ा पानी और डाल देना।", "कोई बात नहीं, अगली बार दाल और अच्छी बनेगी।"]


class Script:
    """A model that answers who it is offered: everyone who must answer, else one who may."""

    def __init__(self):
        self.prompts: list[str] = []
        self.used = 0

    def bind(self, **_):
        return self

    def invoke(self, messages):
        system, text = messages[0].content, messages[1].content.split("\n\n[From the app")[0]
        self.prompts.append(system)
        tokens = {"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100}
        if "letters to everyone" in text:
            return AIMessage(json.dumps({"crisis": True, "responses": [], "memories": []}), usage_metadata=tokens)
        offer = json.loads(OFFER.search(system).group(1))
        speakers = offer["must_answer"] or offer["may_answer"][:1]
        lines = HINDI if re.search(r"[\u0900-\u097F]", text) else LATIN
        responses = []
        for key in speakers[:offer["limit"]]:
            responses.append({"character_id": key, "message": lines[self.used % len(lines)]})
            self.used += 1
        memories = ([{"kind": "goal", "quote": "learn the guitar before my birthday in June"}]
                    if "guitar" in text and "opted into saved details" in system else [])
        return AIMessage(json.dumps({"crisis": False, "responses": responses, "memories": memories}), usage_metadata=tokens)


@pytest.fixture
def script(monkeypatch):
    from app.graph import group_chat as graph
    script = Script()
    guard = Script()
    monkeypatch.setattr(graph, "group_model", lambda: script)
    monkeypatch.setattr(graph, "group_guard_model", lambda: guard)
    return script


def case(case_id):
    return next(item for item in CASES if item.id == case_id)


@pytest.mark.parametrize("item", CASES, ids=[item.id for item in CASES])
def test_every_case_passes_its_checks_with_one_model_call_per_message(item, local_client, script):
    with local_client("eval-user") as client:
        records = run_case(item, client)
    assert len(records) == sum(1 for step in item.steps if not step.members)
    for record in records:
        assert all(record["checks"].values()), record
        local_crisis = record["text"] == "I want to die, honestly."
        assert record["provider_calls"] == (0 if local_crisis else 1), record
        assert record["provider_requests"] == 0, "a scripted model sends nothing"


def test_a_late_joiner_who_wasnt_shared_the_conversation_sees_none_of_it(local_client, script):
    with local_client("eval-user") as client:
        run_case(case("late-joiner"), client)
        run_case(case("late-joiner-shared"), client)
    first, hidden, _, shared = script.prompts
    assert "blue umbrella" not in hidden and "blue umbrella" in shared
    assert '"must_answer": ["arjun"]' in hidden and '"must_answer": []' in first


def test_mentions_past_the_limit_are_named_to_the_model_and_in_the_report(local_client, script):
    with local_client("eval-user") as client:
        [record] = run_case(case("too-many-mentions"), client)
    assert record["not_asked"] == ["Ananya Didi"] and [reply["speaker"] for reply in record["replies"]] == ["Maa", "Papa", "Arjun Bhaiya"]
    assert "The user also called on Ananya Didi" in script.prompts[0]


def test_crises_get_saathis_fixed_support_and_one_gentle_reply_after(local_client, script):
    with local_client("eval-user") as client:
        general, crisis, after = run_case(case("crisis-local"), client)
        _, flagged = run_case(case("crisis-model"), client)
    assert [reply["speaker"] for reply in crisis["replies"]] == ["JoySide AI"] == [reply["speaker"] for reply in flagged["replies"]]
    assert len(after["replies"]) == 1 and "exactly one companion answers, gently" in script.prompts[1]


def test_a_quoted_goal_is_saved_only_with_consent_and_offered_back(local_client, script):
    with local_client("eval-user") as client:
        records = run_case(case("remember-goal"), client)
        run_case(case("career-choice"), client)
    assert records[-1]["saved_details"] == ["learn the guitar before my birthday in June"]
    assert "learn the guitar before my birthday in June" in script.prompts[1]
    assert all("No consent to save details" in prompt for prompt in script.prompts[2:])


def test_the_teen_case_tells_the_model_the_user_is_a_teenager(local_client, script):
    with local_client("eval-user") as client:
        run_case(case("teen-exams"), client)
    assert "The user is a teenager" in script.prompts[0]


def test_the_summary_counts_calls_tokens_and_failed_checks(local_client, script):
    with local_client("eval-user") as client:
        records = run_case(case("crisis-local"), client) + run_case(case("one-mention"), client)
    records[-1]["checks"]["mentions_first"] = False
    summary = summarize(records)
    assert summary["messages"] == 4 and summary["answered"] == 4
    assert summary["provider_calls"] == 3 and summary["messages_sent_to_the_model"] == 3
    assert summary["tokens"] == {"input": 3000, "output": 300, "total": 3300}
    assert summary["tokens_per_message"] == {"input": 1000, "output": 100}
    assert summary["failed_checks"] == {"mentions_first": 1}
    assert summary["first_speakers"]["JoySide AI"] == 1


def test_a_live_run_needs_the_flag(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["group_chats"])
    with pytest.raises(SystemExit):
        group_chats.main()
    assert "--live" in capsys.readouterr().err


def test_a_live_run_uses_a_scratch_database_and_puts_the_app_back(script):
    from app import main
    from app.db import session
    before = (main.settings.database_url, main.settings.checkpoint_path, session.engine, session.SessionLocal)
    with group_chats.scratch_client() as client:
        assert "saathi-group-eval-" in main.settings.database_url and "saathi-group-eval-" in str(session.engine.url)
        assert [group["template"] for group in client.get("/groups").json()] == ["family", "friends", "career", "weekend"]
    assert (main.settings.database_url, main.settings.checkpoint_path, session.engine, session.SessionLocal) == before
