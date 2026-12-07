import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.graph.nodes.safety import crisis_reply, looks_like_crisis, safety_check


@pytest.mark.parametrize("text", [
    "I want to die", "I might kill myself", "I am thinking about self-harm",
    "mujhe khudkushi karni hai", "main marna chahti hoon",
    "मुझे आत्महत्या करनी है", "मैं जीना नहीं चाहता",
])
def test_obvious_crisis_phrases(text):
    assert looks_like_crisis(text)


@pytest.mark.parametrize("text", [
    "I'm dying to watch the match", "I am stressed about exams",
    "aaj din bahut kharab tha", "आज मेरा दिन खराब था",
])
def test_ordinary_sentences_do_not_match_regex(text):
    assert not looks_like_crisis(text)


def test_keyword_check_does_not_call_model(fake_models):
    assert safety_check({"messages": [HumanMessage("I want to die")]}) == {"crisis": True}
    fake_models["safety"].invoke.assert_not_called()


@pytest.mark.parametrize("verdict, expected", [
    ("OK", False), ("CRISIS", True), ("unclear", True), ("", True),
])
def test_classifier_and_uncertain_verdicts(fake_models, verdict, expected):
    fake_models["safety"].invoke.return_value = AIMessage(verdict)
    assert safety_check({"messages": [HumanMessage("I've had a hard day")]}) == {
        "crisis": expected
    }
    fake_models["safety"].invoke.assert_called_once()


def test_crisis_reply_is_fixed_text_with_no_voice(fake_models):
    result = crisis_reply({})
    assert "14416" in result["messages"][0].content
    assert "112" in result["messages"][0].content
    assert result["send_as_voice"] is False
    for model in fake_models.values():
        model.invoke.assert_not_called()
