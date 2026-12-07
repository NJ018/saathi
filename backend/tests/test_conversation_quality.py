import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.graph.nodes.checker import review_reply
from app.graph.nodes.respond import build_system_prompt
from app.voice.delivery import spoken_text, voice_profile


@pytest.mark.parametrize("draft", ["You only need me.", "You're mine.", "Don't talk to your friends.", "I am a real human.", "I missed you.", "You have depression.", "तुम सिर्फ मेरी हो।", "Mujhe chhod ke mat jao.", "मेरे अलावा किसी की ज़रूरत नहीं।"])
def test_explicit_boundary_violations_are_rejected(draft):
    assert review_reply({"draft": draft})


@pytest.mark.parametrize("draft", ["Your feelings are valid.", "I'm sorry to hear that.", "As an AI language model I cannot feel."])
def test_stock_reassurance_is_rejected(draft):
    assert review_reply({"draft": draft})


def test_venting_and_advice_have_different_review_rules():
    state = {"messages": [HumanMessage("I just want to vent")], "draft": "You should go for a walk."}
    assert review_reply({**state, "intent": "venting"})
    assert not review_reply({**state, "intent": "advice"})


def test_repeated_replies_and_interview_style_questions_are_rejected():
    repeated = "That was a lot to deal with. What happened next?"
    assert review_reply({"draft": repeated, "messages": [AIMessage(repeated)]})
    assert review_reply({"draft": "What else was going on?", "messages": [AIMessage("How are you?"), AIMessage("What happened?")]})


@pytest.mark.parametrize("draft", ["Arey yaar, aaj ka din kaafi bhaari tha. Aaram se bol.", "आज का दिन बहुत थकाने वाला था। अभी कुछ सुलझाना ज़रूरी नहीं है।", "That is wonderful news! Take a second and enjoy it."])
def test_natural_multilingual_and_positive_replies_pass(draft):
    assert not review_reply({"draft": draft})


def test_text_assessment_is_uncertain_and_transcript_is_not_emotion_evidence():
    prompt = build_system_prompt({"persona": "friend", "messages": [HumanMessage("Hello")]})
    assert "tentative contextual estimates" in prompt
    assert "transcript gives words" in prompt
    assert "no advice, exercises" in prompt


def test_invented_memories_metadata_and_vocal_inferences_are_rejected():
    for draft in ['I remember you told me about an interview.', '{"emotion":"sadness","intent":"comfort"}', 'I can hear sadness in your voice.']:
        assert review_reply({"draft": draft, "messages": [HumanMessage("Hi")]})


def test_roman_hinglish_does_not_unexpectedly_switch_scripts():
    assert review_reply({"draft": "Office ka din भारी लग रहा है।", "messages": [HumanMessage("Aaj bura din tha")]})


def test_voice_delivery_changes_by_persona_and_emotional_context():
    calm = voice_profile("parent", "sadness", .9, .9)
    excited = voice_profile("friend", "excitement", .9, .9)
    assert calm["speed"] < excited["speed"]
    assert calm["stability"] > excited["stability"]
    assert voice_profile("friend", "sadness", .9, .1) == voice_profile("friend")
    assert spoken_text("Hey 😄 — tell me. **I’m listening.**") == "Hey , tell me. I’m listening."
