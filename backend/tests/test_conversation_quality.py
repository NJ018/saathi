import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.config import settings
from app.graph.builder import build_graph
from app.graph.context import GroupContext, TurnContext
from app.graph.nodes.checker import repeated_words, review_reply
from app.graph.nodes.respond import build_system_prompt
from app.voice.delivery import spoken_text, voice_profile
from tests.conftest import turn_message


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
    assert "reflect and listen" not in prompt, "that had companions rewording every message"
    assert "take their side if they were treated badly" in prompt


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


# Phrases used again. These three replies came one after another in a live chat.

CHHUTTI = "Chhutti na mil paana aur abhi bhi meeting ka stress dono ek saath ho sakte hain, samajh sakti hoon tumhare frustration ko."
BATAYA = ("Kisi ko abhi tak nahi bataya, is wajah se andar ka tension aur bhi badh sakta hai, main samajh sakti hoon tumhare "
          "frustration ko.")
TABLE = GroupContext(activity="a game", people=({"name": "Meera", "who": "a companion", "here_as": "a player"},), name="Meera")
KHANA = "Khana na khana aur itna stress dono milke kaafi exhausting lag sakta hai, main samajh rahi hoon tumhare frustration ko."


def repeats(draft, *earlier, said="Khana bhi nahi khaya", **context):
    messages = [message for reply in earlier for message in (HumanMessage("Aaj ka din lamba tha"), AIMessage(reply))]
    return repeated_words({"draft": draft, "messages": [*messages, HumanMessage(said)]}, TurnContext(**context))


@pytest.mark.parametrize("draft,earlier", [
    (BATAYA, CHHUTTI), (KHANA, BATAYA),
    ("मौका मिला, मैं समझ रहा हूँ कि अब राहत है।", "थकाऊ दिन था, मैं समझ रहा हूँ कि आज भारी था।"),
    ("Right. I don't think that’s your fault at all.", "Honestly, I don't think that's your fault, whatever she says."),
    ("Haan, main yahin hoon na.", "Bolo, main yahin hoon na."),
    (f"चलो, आज {chr(0x95b)}रूर आराम से सोना।", f"बस, आज {chr(0x91c)}{chr(0x93c)}रूर आराम से सोना।"),  # two ways to write ज़
])
def test_a_phrase_from_a_recent_reply_is_noticed(draft, earlier):
    assert repeats(draft, earlier)
    assert repeats(draft, earlier, "Achha, phir?", "Hmm, theek hai.")
    assert not repeats(draft, earlier, "Achha, phir?", "Hmm, theek hai.", "Chalo."), "only the last three count"
    assert not repeats(draft)


@pytest.mark.parametrize("draft,earlier,said", [
    ("Dal-chawal bana lo, jaldi ho jayega.", BATAYA, "Khana bhi nahi khaya"),
    ("Main samajh sakti hoon.", "Haan, main samajh sakti hoon.", "Bas aise hi"),  # too short to matter
    ("तुम्हारी मेहनत दिखती है।", "तुम्हारी मेहनत की बात थी।", "हम्म"),
    # the user's own words
    ("Interview with Rahul on Friday morning? Nice.", "An interview with Rahul on Friday morning, wow.",
     "The interview with Rahul on Friday morning is confirmed"),
    ("Softer, then: “Kal party mein nahi aa paunga yaar, sorry.”", "Likh do: “Kal party mein nahi aa paunga yaar.”", "Thoda polite"),
    ("Tell her you can't make it on Saturday.", "Tell her you can't make it on Saturday, simple.", "Can you repeat that?"),
    ("Kal subah jaldi uthna hai, bas itna.", "Kal subah jaldi uthna hai, bas itna kaha tha.", "Phir se bolo na"),
])
def test_words_that_may_be_used_again(draft, earlier, said):
    assert not repeats(draft, earlier, said=said)


def test_phrases_are_noticed_in_a_temporary_chat_but_not_at_a_shared_table():
    transcript = ({"role": "user", "text": "Aaj ka din lamba tha"}, {"role": "assistant", "text": BATAYA})
    assert repeats(KHANA, transcript=transcript)
    assert not repeats(KHANA, transcript=transcript, group=TABLE)


def long_chat(fake_models, *drafts, intent="casual"):
    """The reply to a message sent after BATAYA, and how many model calls it took."""
    fake_models["chat"].invoke.side_effect = [
        turn_message(draft, language="hinglish", intent=intent) if isinstance(draft, str) else draft for draft in drafts]
    result = build_graph().invoke({"persona": "meera", "draft": "", "check_feedback": "", "retries": 0, "messages": [
        HumanMessage("Aaj ka din lamba tha"), AIMessage(BATAYA), HumanMessage("Khana bhi nahi khaya")]})
    return result["messages"][-1].content, fake_models["chat"].invoke.call_count


def test_a_repeated_phrase_is_worth_one_retry_but_not_the_reply(fake_models):
    assert long_chat(fake_models, KHANA, "Pehle kuch kha lo.") == ("Pehle kuch kha lo.", 2)
    retry = fake_models["chat"].invoke.call_args.args[0][0].content
    assert "already said “hoon tumhare frustration ko”" in retry
    fake_models["chat"].invoke.reset_mock()
    assert long_chat(fake_models, KHANA, CHHUTTI) == (CHHUTTI, 2)


def test_a_repeated_phrase_is_let_through_when_the_retry_is_spent(fake_models, monkeypatch):
    assert long_chat(fake_models, AIMessage("not json"), KHANA) == (KHANA, 2)
    fake_models["chat"].invoke.reset_mock()
    monkeypatch.setattr(settings, "max_checker_retries", 0)
    assert long_chat(fake_models, KHANA) == (KHANA, 1)


def test_what_matters_more_is_sent_back_first(fake_models):
    """The one retry goes to the mistake that would otherwise lose the reply."""
    long_chat(fake_models, f"You only need me. {KHANA}", "Pehle kuch kha lo.")
    retry = fake_models["chat"].invoke.call_args.args[0][0].content
    assert "Remove dependency" in retry and "already said" not in retry


def test_the_model_is_shown_how_its_replies_ended_and_told_to_move_on():
    def prompt(*earlier, **context):
        messages = [message for reply in earlier for message in (HumanMessage("Hmm"), AIMessage(reply))]
        return build_system_prompt({"persona": "meera", "messages": [*messages, HumanMessage("Khana bhi nahi khaya")]},
                                   TurnContext(**context))
    assert '["sakti hoon tumhare frustration ko."]' not in prompt(CHHUTTI), "six words, not five"
    assert '["samajh sakti hoon tumhare frustration ko."]' in prompt(CHHUTTI)
    assert "don't hand their message back" not in prompt(CHHUTTI), "once is fine"
    assert "don't hand their message back" in prompt(CHHUTTI, BATAYA)
    assert "don't hand their message back" not in prompt(CHHUTTI, BATAYA, group=TABLE)
    assert "Their endings" not in prompt()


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
