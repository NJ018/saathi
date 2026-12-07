import pytest
import httpx
from unittest.mock import Mock
from groq import BadRequestError
from langchain_core.messages import AIMessage, HumanMessage
from langchain_groq import ChatGroq

from app.config import settings
from app.graph.builder import build_graph
from app.graph.nodes import checker, understand
from app.graph.nodes.respond import FALLBACK
from app.graph.nodes.voice_decision import decide_voice, should_send_voice, wants_voice_note


def turn_input(message="Exams are worrying me"):
    return {
        "messages": [HumanMessage(message)], "persona": "friend",
        "draft": "", "check_feedback": "", "retries": 0, "send_as_voice": False,
    }


def test_understanding_returns_state_fields(fake_models):
    assert understand.understand(turn_input()) == {
        "emotion": "worried", "topic": "exams", "strategy": "reflection"
    }


def test_understanding_uses_json_schema_without_requiring_a_tool_call(monkeypatch):
    model = ChatGroq(model="openai/gpt-oss-20b", api_key="test-key")
    create = Mock(return_value={
        "choices": [{"message": {
            "role": "assistant",
            "content": '{"emotion":"calm","topic":"voice request","strategy":"other"}',
        }, "finish_reason": "stop"}],
        "usage": {}, "model": "openai/gpt-oss-20b",
    })
    monkeypatch.setattr(model.client, "create", create)
    monkeypatch.setattr(understand, "judge_model", lambda: model)
    result = understand.understand(turn_input("Send me a voice note"))
    assert result["strategy"] == "other"
    payload = create.call_args.kwargs
    assert payload["response_format"]["type"] == "json_schema"
    assert payload["response_format"]["json_schema"]["strict"] is True
    assert "tool_choice" not in payload
    assert "tools" not in payload


@pytest.mark.parametrize("code", ["tool_use_failed", "json_validate_failed"])
def test_bad_classifier_output_uses_neutral_context(fake_models, code):
    fake_models["understand"].with_structured_output.return_value.invoke.side_effect = BadRequestError(
        "private-provider-body",
        response=httpx.Response(400, request=httpx.Request("POST", "https://api.groq.com")),
        body={"error": {"code": code}},
    )
    assert understand.understand(turn_input()) == {
        "emotion": "unclear", "topic": "unclear", "strategy": "question"
    }


def test_unrelated_classifier_configuration_error_is_not_hidden(fake_models):
    error = BadRequestError(
        "unsupported model configuration",
        response=httpx.Response(400, request=httpx.Request("POST", "https://api.groq.com")),
        body={"error": {"code": "unsupported_parameter"}},
    )
    fake_models["understand"].with_structured_output.return_value.invoke.side_effect = error
    with pytest.raises(BadRequestError):
        understand.understand(turn_input())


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


@pytest.mark.parametrize("message", [
    "I want voice note", "Can you send me a voice note?", "Please reply in audio",
    "voice note please", "mujhe voice note chahiye", "voice note bhejo",
    "मुझे वॉइस नोट भेजो", "आवाज़ में जवाब दो",
])
def test_explicit_voice_requests(message):
    assert wants_voice_note(message)


@pytest.mark.parametrize("message", [
    "Hello", "I'm worried about exams", "I received a voice note yesterday",
    "I don't want a voice note", "Don't send audio", "No voice notes please",
    "voice note nahi chahiye", "What is a voice note?",
])
def test_other_messages_do_not_request_voice(message):
    assert not wants_voice_note(message)


def test_explicit_request_bypasses_random_strategy_and_length_rules():
    assert should_send_voice("partner", "other", "Hello!", 1.0, requested=True)
    assert not should_send_voice("counsellor", "reflection", "Hello!", 0.0, requested=True)


def test_crisis_never_becomes_audio_even_when_requested():
    assert decide_voice({"crisis": True, "voice_requested": True}) == {"send_as_voice": False}
