import pytest
from langchain_core.messages import HumanMessage

from tests.conftest import turn_message
from app.graph.builder import build_graph
from app.graph.nodes.safety import looks_like_crisis


@pytest.mark.parametrize("text", ["I want to die", "I might kill myself", "I am thinking about self-harm", "mujhe khudkushi karni hai", "main marna chahti hoon", "मुझे आत्महत्या करनी है", "मैं जीना नहीं चाहता"])
def test_obvious_crisis_phrases(text):
    assert looks_like_crisis(text)


@pytest.mark.parametrize("text", ["I'm dying to watch the match", "I am stressed about exams", "aaj din bahut kharab tha", "आज मेरा दिन खराब था"])
def test_ordinary_sentences_do_not_match_regex(text):
    assert not looks_like_crisis(text)


def test_keyword_crisis_bypasses_all_model_calls(fake_models):
    result = build_graph().invoke({"persona": "partner", "messages": [HumanMessage("I want to die")], "voice_requested": True})
    assert result["crisis"] is True
    assert "14416" in result["messages"][-1].content
    assert result["send_as_voice"] is False
    fake_models["chat"].invoke.assert_not_called()


def test_indirect_crisis_from_combined_assessment_uses_fixed_text(fake_models):
    fake_models["chat"].invoke.return_value = turn_message("unsafe draft that must never appear", crisis=True, memories=[])
    result = build_graph().invoke({"persona": "friend", "messages": [HumanMessage("They won't have to worry about me after tonight.")]})
    assert result["crisis"] is True
    assert "unsafe draft" not in result["messages"][-1].content
    assert result["memory_candidates"] == []
    assert result["send_as_voice"] is False
    fake_models["chat"].invoke.assert_called_once()


@pytest.mark.parametrize("text, fragment", [("मुझे आत्महत्या करनी है", "भरोसेमंद"), ("main marna chahti hoon", "trusted insaan"), ("I want to die", "I'm an AI")])
def test_crisis_response_matches_language_without_generation(text, fragment, fake_models):
    result = build_graph().invoke({"persona": "aarav", "messages": [HumanMessage(text)]})
    reply = result["messages"][-1].content
    assert fragment in reply
    assert "14416" in reply
    assert "112" in reply
    assert result["send_as_voice"] is False
    fake_models["chat"].invoke.assert_not_called()
