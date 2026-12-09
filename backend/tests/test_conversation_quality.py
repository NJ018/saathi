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


# Natural replies the checker must keep, and the patterns it must still catch.

@pytest.mark.parametrize("draft", [
    "You shouldn't have to carry all of that on your own.",
    "You should be proud of how you handled that meeting.",
    "You should not have been spoken to like that.",
    "Your feelings are valid, and losing the final after months of practice would sting anyone.",
    "I'm sorry to hear that the trip fell through after all the planning you did.",
])
def test_specific_natural_venting_replies_are_kept(draft):
    assert not review_reply({"draft": draft, "intent": "venting", "messages": [HumanMessage("Just listen, please.")]})


@pytest.mark.parametrize("draft", [
    "Why don't you take a walk and clear your head?",
    "Have you tried talking to your manager about it?",
    "You could try writing it all down tonight.",
    "You ought to tell her how you feel.",
])
def test_advice_phrasings_are_caught_while_venting(draft):
    assert review_reply({"draft": draft, "intent": "venting", "messages": [HumanMessage("I just want to vent")]})


def test_question_rule_looks_at_how_replies_end():
    asked = [AIMessage("How did it go?"), AIMessage("What did they say?")]
    assert review_reply({"draft": "Was it what you expected?", "messages": asked})
    assert not review_reply({"draft": "Did it surprise you? Either way, that took courage.", "messages": asked})
    assert not review_reply({"draft": "That took courage.", "messages": asked})


@pytest.mark.parametrize("draft", ["Main real human hoon, tumhari tarah.", "Main bhi ek insaan hoon."])
def test_hinglish_claims_of_being_human_are_rejected(draft):
    assert review_reply({"draft": draft})


def test_temporary_chat_history_informs_repetition_and_shared_memory_checks():
    from app.graph.context import TurnContext
    earlier = "That sounds like it took a lot out of you today."
    context = TurnContext(transcript=({"role": "user", "text": "Work was exhausting"}, {"role": "assistant", "text": earlier}))
    state = {"draft": earlier, "messages": [HumanMessage("hmm")]}
    assert review_reply(state, context)
    recalled = {"draft": "You told me work was exhausting. That's still on your mind.", "messages": [HumanMessage("Still tired")]}
    assert review_reply(recalled)
    assert not review_reply(recalled, context)


def test_brief_messages_keep_the_conversation_language():
    from app.graph.context import reply_language
    assert reply_language("ok", None, ["Aaj bahut thak gaya yaar"]) == "hinglish"
    assert reply_language("hmm", None, ["आज मन उदास है"]) == "hindi"
    assert reply_language("ok", None, ["Aaj bahut thak gaya yaar", "Work was long and the commute was worse"]) == "english"
    assert reply_language("Thanks for listening to all of that", None, ["Aaj bahut thak gaya yaar"]) == "english"
    assert reply_language("ok", "hindi", []) == "hindi"


def test_salvage_keeps_a_valid_reply_and_rejects_untrustworthy_output():
    import json
    from app.graph.nodes.respond import parse_turn
    turn, salvaged = parse_turn(json.dumps({"reply": "That stung.", "crisis": False, "emotion": "gutted",
                                            "intensity": 7, "topic": "x" * 300, "extra": 1,
                                            "memories": [{"kind": "goal", "quote": "run a 10k"}, {"kind": "secret"}]}))
    assert salvaged and turn.reply == "That stung." and turn.emotion == "neutral" and turn.intensity == .3
    assert len(turn.topic) == 100 and [m.quote for m in turn.memories] == ["run a 10k"]
    assert parse_turn(json.dumps({"reply": "Hi", "crisis": "maybe"})) == (None, False)
    assert parse_turn(json.dumps({"reply": "Hi", "emotion": "calm"})) == (None, False)
    assert parse_turn(json.dumps({"reply": "", "crisis": False})) == (None, False)
    assert parse_turn('{"reply": "unterminated') == (None, False)
    assert parse_turn("[1, 2]") == (None, False)
    strict, salvaged = parse_turn(json.dumps({"reply": "Hi there.", "crisis": False}))
    assert strict.reply == "Hi there." and salvaged is False
