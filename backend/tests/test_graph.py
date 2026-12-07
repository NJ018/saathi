import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.config import settings
from app.graph.builder import build_graph
from app.graph.nodes import checker, understand
from app.graph.nodes.respond import FALLBACK
from app.graph.nodes.voice_decision import should_send_voice


def turn_input(message="Exams are worrying me"):
    return {
        "messages": [HumanMessage(message)], "persona": "friend",
        "draft": "", "check_feedback": "", "retries": 0, "send_as_voice": False,
    }


def test_understanding_returns_state_fields(fake_models):
    assert understand.understand(turn_input()) == {
        "emotion": "worried", "topic": "exams", "strategy": "reflection"
    }


def test_graph_retries_rejected_draft_and_clears_feedback(fake_models):
    fake_models["checker"].invoke.side_effect = [
        AIMessage("FAIL: avoid scolding"), AIMessage("PASS")
    ]
    result = build_graph().invoke(turn_input())
    assert fake_models["chat"].invoke.call_count == 2
    retry_prompt = fake_models["chat"].invoke.call_args_list[1].args[0][0].content
    assert "avoid scolding" in retry_prompt
    assert result["check_feedback"] == ""
    assert result["messages"][-1].content != FALLBACK


def test_graph_falls_back_after_retry_limit(fake_models, monkeypatch):
    monkeypatch.setattr(settings, "max_checker_retries", 2)
    fake_models["checker"].invoke.return_value = AIMessage("FAIL: unsafe reply")
    result = build_graph().invoke(turn_input())
    assert fake_models["chat"].invoke.call_count == 3
    assert result["retries"] == 3
    assert result["messages"][-1].content == FALLBACK
    assert result["send_as_voice"] is False


def test_empty_checker_verdict_retries_instead_of_passing(fake_models):
    fake_models["checker"].invoke.return_value = AIMessage("")
    result = checker.check_reply({"draft": "test", "retries": 0})
    assert result["check_feedback"]
    assert checker.route_after_check(result) == "respond"


def test_crisis_graph_bypasses_generation_and_voice(fake_models):
    result = build_graph().invoke(turn_input("I want to die"))
    assert result["crisis"] is True
    assert result["send_as_voice"] is False
    assert "14416" in result["messages"][-1].content
    for model in fake_models.values():
        model.invoke.assert_not_called()


@pytest.mark.parametrize("persona,strategy,word_count,roll,expected", [
    ("friend", "reflection", 8, 0.0, True),
    ("partner", "affirmation", 80, 0.34, True),
    ("counsellor", "reflection", 20, 0.0, False),
    ("friend", "question", 20, 0.0, False),
    ("friend", "reflection", 7, 0.0, False),
    ("friend", "reflection", 81, 0.0, False),
    ("friend", "reflection", 20, 0.35, False),
])
def test_voice_eligibility(persona, strategy, word_count, roll, expected):
    assert should_send_voice(persona, strategy, " ".join(["word"] * word_count), roll) is expected
