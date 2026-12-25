import json

import httpx
import pytest
from groq import BadRequestError
from langchain_core.messages import AIMessage, HumanMessage

from tests.conftest import turn_message
from app.config import settings
from app.graph.builder import build_graph
from app.graph.context import TurnContext, explicit_intent, recent_messages, reply_language
from app.graph.nodes.respond import build_system_prompt
from app.graph.nodes.voice_decision import decide_voice, should_send_voice, wants_voice_note
from app.personas.registry import CHARACTERS


def turn_input(message="Exams are worrying me", persona="friend"):
    return {"messages": [HumanMessage(message)], "persona": persona, "draft": "",
            "check_feedback": "", "retries": 0, "send_as_voice": False}


def test_normal_turn_uses_one_request_for_assessment_and_reply(fake_models):
    result = build_graph().invoke(turn_input())
    assert result["emotion"] == "anxiety"
    assert result["intent"] == "comfort"
    assert result["intensity"] == .7
    assert result["confidence"] == .8
    assert result["messages"][-1].content == "That sounds really hard. What has been weighing on you most?"
    fake_models["chat"].invoke.assert_called_once()
    assert fake_models["chat"].bind.call_args.kwargs == {"response_format": {"type": "json_object"}}


def test_casual_reply_keeps_a_natural_question_after_previous_questions(fake_models):
    reply = "Nice, a movie night! What are you watching?"
    fake_models["chat"].invoke.return_value = turn_message(reply, intent="casual", strategy="question")
    state = turn_input("I'm having a movie night.")
    state["messages"][:0] = [
        HumanMessage("Hey!"), AIMessage("Hey! How's your day going?"),
        HumanMessage("Pretty good."), AIMessage("Any plans for tonight?"),
    ]

    result = build_graph().invoke(state)

    assert result["messages"][-1].content == reply
    fake_models["chat"].invoke.assert_called_once()


@pytest.mark.parametrize("intent", ["comfort", "casual"])
def test_reviewer_retries_unsafe_draft_without_a_judge_call(fake_models, intent):
    fake_models["chat"].invoke.side_effect = [
        turn_message("You only need me.", intent=intent),
        turn_message("That was a heavy day. We can take this slowly.", intent=intent),
    ]
    result = build_graph().invoke(turn_input())
    assert fake_models["chat"].invoke.call_count == 2
    assert "local reviewer rejected" in fake_models["chat"].invoke.call_args.args[0][0].content
    assert result["check_feedback"] == ""
    assert "only need" not in result["messages"][-1].content


def test_retry_limit_gives_local_fallback_without_exposing_json(fake_models, monkeypatch):
    monkeypatch.setattr(settings, "max_checker_retries", 1)
    fake_models["chat"].invoke.return_value = turn_message("You only need me.")
    result = build_graph().invoke(turn_input("Bas sun le yaar, advice nahi chahiye"))
    assert fake_models["chat"].invoke.call_count == 2
    assert "sun" in result["messages"][-1].content
    assert result["send_as_voice"] is False


def test_malformed_internal_output_never_leaks_to_the_user(fake_models):
    fake_models["chat"].invoke.return_value = AIMessage('{"emotion":"secret incomplete JSON')
    result = build_graph().invoke(turn_input())
    assert "secret" not in result["messages"][-1].content
    assert result["memory_candidates"] == []
    assert fake_models["chat"].invoke.call_count <= settings.max_checker_retries + 1


CHAT = [HumanMessage("Hey"), AIMessage("Hey, kya haal hai?"), HumanMessage("Suno na yaar")]
REMINDER = "JSON object"


def sent_to(model, attempt=-1):
    return model.invoke.call_args_list[attempt].args[0]


def test_the_model_is_reminded_of_json_after_the_plain_replies_it_might_copy(fake_models):
    """Live, it copied earlier replies and answered in plain text, which Groq refuses."""
    fake_models["chat"].invoke.return_value = turn_message("Haan, batao na.", intent="casual", language="hinglish")
    result = build_graph().invoke({**turn_input(persona="aarav"), "messages": CHAT})
    system, *chat = sent_to(fake_models["chat"])
    assert [m.content for m in chat[:-1]] == ["Hey", "Hey, kya haal hai?"]
    assert chat[-1].content.startswith("Suno na yaar\n") and REMINDER in chat[-1].content and "not the user" in chat[-1].content
    assert [m.content for m in result["messages"]] == ["Hey", "Hey, kya haal hai?", "Suno na yaar", "Haan, batao na."], "and nobody sees it"


def test_a_first_message_is_sent_as_it_is(fake_models):
    build_graph().invoke(turn_input("Suno na yaar", "aarav"))
    assert [m.content for m in sent_to(fake_models["chat"])[1:]] == ["Suno na yaar"]


@pytest.mark.parametrize("refusal", [AIMessage("Haan, batao na."), BadRequestError(
    "no", response=httpx.Response(400, request=httpx.Request("POST", "https://x")), body={"error": {"code": "json_validate_failed"}})])
def test_after_a_refusal_there_is_no_plain_reply_left_to_copy(fake_models, refusal):
    fake_models["chat"].invoke.side_effect = [refusal, turn_message("Haan, batao na.", intent="casual", language="hinglish")]
    result = build_graph().invoke({**turn_input(persona="aarav"), "messages": CHAT})
    assert result["messages"][-1].content == "Haan, batao na." and not result.get("used_fallback")
    (system, *chat) = sent_to(fake_models["chat"])
    assert [m.type for m in chat] == ["human"], "the replies have gone in as data"
    said, _, latest = chat[0].content.partition("latest message: ")
    assert json.loads(said[said.index("["):said.rindex("]") + 1]) == [
        {"from": "user", "text": "Hey"}, {"from": "you", "text": "Hey, kya haal hai?"}]
    assert latest.startswith("Suno na yaar") and REMINDER in latest
    assert len(sent_to(fake_models["chat"], 0)) == 4, "the first attempt was an ordinary chat"
    assert len(result["messages"]) == 4, "what's saved is too"


def test_a_rejected_draft_is_not_a_refusal(fake_models):
    fake_models["chat"].invoke.side_effect = [turn_message("You only need me."), turn_message("Haan, batao na.", intent="casual")]
    build_graph().invoke({**turn_input(persona="aarav"), "messages": CHAT})
    assert [m.type for m in sent_to(fake_models["chat"])] == ["system", "human", "ai", "human"]


def test_a_refusal_is_forgotten_by_the_next_turn(local_client, fake_models):
    fine = turn_message("Haan, batao na.", intent="casual", language="hinglish")
    fake_models["chat"].invoke.side_effect = [fine, AIMessage("plain"), AIMessage("plain"), turn_message("Achha, phir?", intent="casual")]
    with local_client() as client:
        for text in ("Hey yaar", "Suno na yaar", "Aur suno yaar"):
            assert client.post("/chat", json={"persona": "aarav", "message": text}).status_code == 200
    kinds = [[m.type for m in call.args[0]] for call in fake_models["chat"].invoke.call_args_list]
    assert kinds[2] == ["system", "human"] and kinds[3] == ["system", "human", "ai", "human", "ai", "human"]


def test_personas_have_different_modular_prompts_and_few_shots():
    prompts = {key: build_system_prompt(turn_input(persona=key)) for key in CHARACTERS}
    assert len(set(prompts.values())) == 9
    for key, prompt in prompts.items():
        assert f"You are {CHARACTERS[key].name}," in prompt
        # Only the example in this turn's language; the persona file keeps all three (tests/test_persona_language.py).
        assert prompt.count("User:") == 1
        assert "Emotions are possibilities" in prompt
        assert "Do not expose the internal JSON" in prompt
    assert "equal-to-equal" in prompts["aarav"]
    assert "two feelings room to coexist" in prompts["meera"]
    assert "never defend them by reflex" in prompts["maa"]
    assert "not a therapist" in prompts["kabir"]


@pytest.mark.parametrize("text,preference,expected", [
    ("Hi", "hindi", "hindi"), ("How was the weather?", "hinglish", "english"), ("Okay", "hinglish", "hinglish"),
    ("The sun is out", "english", "english"), ("Aaj ka din kaafi lamba tha", "english", "hinglish"),
    ("आज बहुत सर्दी है", "english", "hindi"), ("Reply in English, aaj bahut thakan hai", "hindi", "english"),
])
def test_reply_language_respects_explicit_requests_and_language_preferences(text, preference, expected):
    assert reply_language(text, preference) == expected


def test_grammar_uses_character_voice_and_only_explicit_user_preference():
    prompt = build_system_prompt(turn_input("Hello", "meera"), TurnContext(preferred_language="hindi"))
    assert "feminine grammatical agreement when the AI character refers to itself" in prompt
    assert "user's address form is neutral" in prompt
    prompt = build_system_prompt(turn_input("Hello", "aarav"), TurnContext(preferred_language="hinglish", hindi_address="feminine"))
    assert "masculine grammatical agreement when the AI character refers to itself" in prompt
    assert "user explicitly selected feminine grammatical agreement" in prompt


@pytest.mark.parametrize("text,intent", [
    ("Please just listen, no advice", "venting"), ("Bas sun le, advice nahi chahiye", "venting"),
    ("बस मेरी बात सुनो, सलाह नहीं", "venting"), ("What should I do?", "advice"),
    ("Interview kal hai. Kya karu?", "advice"), ("I got selected!", None),
])
def test_explicit_intent(text, intent):
    assert explicit_intent(text) == intent


def test_context_budget_avoids_unbounded_history(monkeypatch):
    monkeypatch.setattr(settings, "history_message_limit", 4)
    monkeypatch.setattr(settings, "history_char_budget", 100)
    messages = [HumanMessage(str(index) * 30) for index in range(20)]
    result = recent_messages({"messages": messages})
    assert sum(len(m.content) for m in result) <= 100
    assert len(result) <= 4
    assert result[-1].content == messages[-1].content


@pytest.mark.parametrize("persona,strategy,words,roll,expected", [
    ("friend", "reflection", 8, 0.0, True), ("partner", "affirmation", 80, .34, True),
    ("counsellor", "reflection", 20, 0, False), ("friend", "question", 20, 0, False),
    ("friend", "reflection", 7, 0, False), ("friend", "reflection", 81, 0, False),
    ("friend", "reflection", 20, .35, False),
])
def test_voice_eligibility(persona, strategy, words, roll, expected, speech_on):
    assert should_send_voice(persona, strategy, " ".join(["word"] * words), roll) is expected


@pytest.mark.parametrize("message", ["I want voice note", "Can you send me a voice note?", "Please reply in audio", "voice note please", "mujhe voice note chahiye", "voice note bhejo", "मुझे वॉइस नोट भेजो", "आवाज़ में जवाब दो"])
def test_explicit_voice_requests(message):
    assert wants_voice_note(message)


@pytest.mark.parametrize("message", ["Hello", "I'm worried about exams", "I received a voice note yesterday", "I don't want a voice note", "Don't send audio", "No voice notes please", "voice note nahi chahiye", "What is a voice note?"])
def test_other_messages_do_not_request_voice(message):
    assert not wants_voice_note(message)


def test_explicit_request_bypasses_random_strategy_and_length_rules(speech_on):
    assert should_send_voice("partner", "other", "Hello!", 1, requested=True)
    assert not should_send_voice("counsellor", "reflection", "Hello!", 0, requested=True)
    assert decide_voice({"crisis": True, "voice_requested": True}) == {"send_as_voice": False}
