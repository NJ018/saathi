"""Which language a companion replies in, and which language a game's own content uses.

A conversation follows the user (app.graph.context.reply_language): an explicit request, then the language
the latest message is written in, then the last user message that showed one, then the saved preference,
then English. Game content follows the saved preference alone (content_language). All offline: a scripted
model stands in for Groq.
"""
import json
from random import Random
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.api import chat
from app.config import settings
from app.db.models import User
from app.games.love_talk import bank as love_talk_bank
from app.games.quiz import bank as quiz_bank
from app.games.truth_or_dare import bank as tod_bank
from app.games.twenty_questions import bank as tq_bank
from app.games.would_you_rather import bank as wyr_bank
from app.graph.builder import build_graph
from app.graph.context import (RECENT_MESSAGES, TurnContext, content_language, detected_language, known_preference,
                               language_hint, reply_language, requested_language, says_little, turn_language)
from app.graph.nodes.respond import build_system_prompt, fallback
from app.graph.nodes.safety import crisis_reply
from app.personas.registry import CHARACTERS, render_prompt
from app.services import games as game_service
from app.services import truth_or_dare
from tests import test_truth_or_dare_api as tod
from tests.conftest import turn_message

DIRECTIVE = {"english": "Use natural English for this turn.",
             "hinglish": "Use natural Roman-script Hinglish for this turn.",
             "hindi": "Use natural Hindi in Devanagari for this turn."}


def profile(language):
    return {"preferred_name": "Asha", "age": 30, "preferred_language": language}


def state(*said, persona="aarav"):
    """A chat so far: strings are the user's messages and AIMessages the companion's replies."""
    messages = [item if isinstance(item, AIMessage) else HumanMessage(item) for item in said]
    return {"messages": messages, "persona": persona, "draft": "", "check_feedback": "", "retries": 0,
            "send_as_voice": False}


def directive(prompt):
    return next(language for language, text in DIRECTIVE.items() if text in prompt)


# --- Reading a message's own language --------------------------------------------------------

@pytest.mark.parametrize("text", [
    "How was your day?", "What do you think about this?",
    "I went to Delhi and had chai with Aarav.",                 # names, places and food don't make it Hindi
    "I'm going to the mandir with my nani", "Had paneer tikka and lassi at Chandni Chowk",
    "I'm so tired yaar",                                         # one Hindi word in an English sentence
    "Love you yaar, see you tomorrow",
])
def test_english_stays_english_even_with_indian_words_in_it(text):
    assert detected_language(text) == "english"


@pytest.mark.parametrize("text", [
    "Aaj tumhara din kaisa tha?", "Mujhe tumse kuch baat karni hai", "Aaj mera din kaafi stressful tha.",
    "Mai thik hu, tum batao", "Bhai kya scene hai", "Tum kab aaogi?", "Khana kha liya?",
    "I think mujhe rest chahiye",                                # English words, Hindi sentence
    "My boss is so annoying yaar, kya karu",                     # half and half
])
def test_roman_hindi_and_hinglish_are_hinglish(text):
    assert detected_language(text) == "hinglish"


@pytest.mark.parametrize("spellings", [
    ("bahut thak gaya", "bohot thak gaya", "bhot thak gya"),
    ("nahi pata", "nhi pata", "nahin pata"),
    ("kyun nahi", "kyu nhi", "kyon nai"),
    ("theek hoon", "thik hun", "thik hu"),
    ("Kal office me bohot kaam tha", "kal office mein bahut kaam tha", "Kal office me bht kaam tha yaar"),
])
def test_common_spellings_of_roman_hindi_are_recognised(spellings):
    assert {detected_language(text) for text in spellings} == {"hinglish"}


@pytest.mark.parametrize("text", ["आज तुम्हारा दिन कैसा था?", "मुझे तुमसे कुछ बात करनी है", "मेरा meeting बहुत लंबा था"])
def test_devanagari_is_hindi_even_with_english_words_in_it(text):
    assert detected_language(text) == "hindi"


def test_quoted_words_are_not_the_users_own_language():
    assert detected_language('What does "kya haal hai" mean?') == "english"
    assert detected_language("He wrote “नमस्ते” on the card") == "english"
    # The evaluations' script check still sees any Devanagari in a reply.
    assert language_hint("He wrote “नमस्ते” on the card") == "hindi"


def test_a_message_with_no_language_signal_is_unknown_rather_than_english():
    assert detected_language("Delhi trip planning") is None
    assert language_hint("Delhi trip planning") == "english"


# --- Explicit requests ----------------------------------------------------------------------

@pytest.mark.parametrize("text, language", [
    ("Please reply in English", "english"), ("reply in english pls", "english"), ("Switch to English", "english"),
    ("Actually, can we talk in English now?", "english"), ("English please", "english"),
    ("इंग्लिश में बोलो", "english"), ("Angrezi mein batao", "english"),
    ("Hinglish mein baat karo", "hinglish"), ("Can we talk in Hinglish today?", "hinglish"),
    ("Roman Hindi mein likho", "hinglish"), ("हिंग्लिश में बात करो", "hinglish"),
    ("हिंदी में जवाब दो", "hindi"), ("Please reply in Hindi", "hindi"), ("Hindi mein jawab do", "hindi"),
    ("Pls hindi me bolo", "hindi"), ("Let's talk in hindi", "hindi"), ("Can you write in Devanagari?", "hindi"),
    ("In Hindi?", "hindi"),
])
def test_explicit_requests_name_the_language(text, language):
    assert requested_language(text) == language


@pytest.mark.parametrize("text", [
    "I watched a Hindi movie yesterday", "What does this Hindi word mean?", "How do you say thank you in Hindi?",
    "My mom said 'reply in Hindi' lol", 'She texted "talk to me in English" and left',
    "I usually speak to my parents in Hindi", "My English exam is tomorrow",
    "English mein mera haath thoda tight hai", "Hindi me bolna mushkil hai", "What is Devanagari?",
])
def test_mentions_quotes_and_questions_about_words_are_not_requests(text):
    assert requested_language(text) is None


def test_a_request_wins_over_the_language_it_is_written_in_and_the_preference():
    assert reply_language("Reply in English, aaj bahut thakan hai", "hindi") == "english"
    assert reply_language("Hinglish mein baat karo", "english") == "hinglish"
    assert reply_language("Please reply in Hindi", "english") == "hindi"


def test_a_request_carries_over_brief_replies_but_not_over_a_message_in_another_language():
    assert reply_language("ok", "hinglish", ["Please reply in English"]) == "english"
    assert reply_language("👍", "english", ["Hindi mein jawab do", "hmm"]) == "hindi"
    assert reply_language("Aaj kya hua pata hai?", "english", ["Please reply in English"]) == "hinglish"
    assert reply_language("I had a long day", "hinglish", ["Hinglish mein baat karo"]) == "english"


# --- Short and ambiguous messages ------------------------------------------------------------

@pytest.mark.parametrize("text", ["Okay", "ok", "Hmm", "hmmm", "Yes", "No", "Haan", "Nice", "Really?", "😂", "❤️",
                                  "👍", "ok yaar", "Haan ji", "haha", "Achha?", "Thank you", ""])
def test_acknowledgements_and_emoji_say_little(text):
    assert says_little(text)


@pytest.mark.parametrize("text", ["Thik hai", "Kya?", "Kya hua", "हाँ", "Okay, I'll try that", "Sab badhiya"])
def test_a_short_message_with_a_real_signal_is_read_as_it_is(text):
    assert not says_little(text)


@pytest.mark.parametrize("latest, earlier, language", [
    ("Okay", ["How was your day?", "Work was long and tiring"], "english"),
    ("Okay", ["Aaj bahut thak gaya yaar"], "hinglish"),
    ("😂", ["आज मन उदास है"], "hindi"),
    ("Haan", ["Kal milte hain phir"], "hinglish"),
    ("Haan", ["Work was long today"], "english"),
    ("👍", ["Mujhe tumse kuch baat karni hai", "ok", "hmm"], "hinglish"),             # brief ones are skipped
    ("ok", ["आज मन उदास है", "Aaj kuch theek nahi laga", "Anyway, I watched a film tonight"], "english"),
])
def test_a_message_that_says_little_continues_the_last_one_that_said_something(latest, earlier, language):
    assert reply_language(latest, "hindi" if language != "hindi" else "english", earlier) == language


@pytest.mark.parametrize("text", ["Jaldi aaogi?", "Jaldi aaoge na?", "Dono.", "Pasand.", "Dono pasand hain",
                                  "Zaroor milenge", "Zaroor aaunga", "Kal aaungi", "Aao, baitho"])
def test_hindi_words_the_list_used_to_miss_now_show_hinglish(text):
    # Phase 6: "jaldi", "dono", "pasand", "zaroor" and the forms of "aao" were missing, so these messages
    # followed an earlier English message or an English preference.
    assert not says_little(text)
    assert reply_language(text, "english", ["How was your day?"]) == "hinglish"


@pytest.mark.parametrize("earlier, language", [(["Want to watch a film later?"], "english"),
                                               (["Film dekhne chalein kya?"], "hinglish")])
def test_zaroor_on_its_own_agrees_like_haan_and_continues_the_conversation(earlier, language):
    assert says_little("Zaroor.") and says_little("zarur!")
    assert reply_language("Zaroor.", "hindi", earlier) == language


def test_no_english_wording_in_the_game_banks_reads_as_hinglish():
    """Every English wording the banks and Love Talk's files hold, about 18,000, guards the word lists
    against English false positives. Quiz movie and nostalgia choices keep Hindi titles as they are
    ("Kal Ho Naa Ho"), so those three files may read as Hinglish."""
    def english(value):
        if isinstance(value, dict) and set(value) == {"en", "hinglish"}:
            yield value["en"]
        elif isinstance(value, (dict, list)):
            for item in value.values() if isinstance(value, dict) else value:
                yield from english(item)

    files = [tod_bank.PATH, wyr_bank.PATH, tq_bank.PATH, *sorted(quiz_bank.QUESTION_DIR.glob("*.json")),
             *sorted(love_talk_bank.SOURCE.glob("*.json"))]
    texts = [(path.name, text) for path in files for text in english(json.loads(path.read_text(encoding="utf-8")))]
    assert len(texts) > 18_000
    titles = {"movie.json", "movie-clue.json", "nostalgia.json"}
    assert [text for name, text in texts if name not in titles and detected_language(text) in ("hinglish", "hindi")] == []


def test_the_user_can_switch_languages_naturally():
    said = []
    for message, language in [("How was your day?", "english"), ("Aaj mera din kaafi stressful tha.", "hinglish"),
                              ("I think I just need some rest.", "english"), ("ok", "english"),
                              ("Kuch nahi yaar, bas thak gaya", "hinglish"), ("hmm", "hinglish")]:
        assert reply_language(message, "hinglish", said) == language, message
        said.append(message)


def test_only_recent_messages_carry_on():
    old = ["Aaj bahut thak gaya yaar"]
    assert reply_language("ok", "english", old + ["hmm"] * (RECENT_MESSAGES - 1)) == "hinglish"
    assert reply_language("ok", "english", old + ["hmm"] * RECENT_MESSAGES) == "english"


def test_a_reply_in_the_wrong_language_does_not_steer_the_next_turn():
    chat_so_far = state("Work was long and tiring today", AIMessage("Arre yaar, kya hua aaj? Batao na."), "ok")
    assert directive(build_system_prompt(chat_so_far, TurnContext(preferred_language="hinglish"))) == "english"
    chat_so_far = state("Aaj kya hua pata hai", AIMessage("Oh no, what happened today?"), "Kuch nahi yaar, bas thak gaya")
    assert directive(build_system_prompt(chat_so_far, TurnContext(preferred_language="english"))) == "hinglish"


# --- The saved preference --------------------------------------------------------------------

@pytest.mark.parametrize("preference, known", [
    ("english", "english"), ("hindi", "hindi"), ("hinglish", "hinglish"),
    ("Hindi", "hindi"), (" hinglish ", "hinglish"),                     # stray case and spaces
    (None, None), ("en", None), ("french", None), ("", None), (7, None),
])
def test_the_preference_is_the_fallback_and_unknown_values_mean_english(preference, known):
    assert known_preference(preference) == known
    assert reply_language("👍", preference) == (known or "english")


def test_an_unknown_stored_preference_no_longer_breaks_the_prompt():
    assert directive(build_system_prompt(state("ok"), TurnContext(preferred_language="fr"))) == "english"


# --- Game content ----------------------------------------------------------------------------

@pytest.mark.parametrize("preference, language", [
    ("english", "english"), ("hindi", "hinglish"), ("hinglish", "hinglish"), ("HINDI", "hinglish"),
    (None, "english"), ("french", "english"),
])
def test_game_content_follows_the_preference_with_hindi_as_roman_hinglish(preference, language):
    assert content_language(preference) == language


def test_game_content_language_leaves_the_stored_preference_alone():
    account = User(id="u1", name="Asha", age=30, preferred_language="hindi")
    assert content_language(account.preferred_language) == "hinglish"
    assert account.preferred_language == "hindi"


# --- One language for the whole turn ---------------------------------------------------------

@pytest.mark.parametrize("message, language", [
    ("How was your day?", "english"), ("Aaj tumhara din kaisa tha?", "hinglish"), ("आज तुम्हारा दिन कैसा था?", "hindi"),
    ("Please reply in English", "english"), ("Hinglish mein baat karo", "hinglish"), ("हिंदी में जवाब दो", "hindi"),
])
def test_the_prompt_directs_the_turns_language(message, language):
    prompt = build_system_prompt(state(message), TurnContext(preferred_language="english"))
    assert directive(prompt) == language
    assert "Earlier messages and examples in other languages do not change this instruction." in prompt


def test_a_language_the_caller_settled_beats_whatever_its_cue_says():
    cue = "[From the game, not the user: aaj tumhari baari hai. Reply in Hinglish.]"
    assert directive(build_system_prompt(state(cue), TurnContext(language="english"))) == "english"
    assert turn_language(state(cue), TurnContext(language="hindi")) == "hindi"
    # Anything else is ignored, and the turn follows the message as usual.
    assert turn_language(state("Aaj kya hua?"), TurnContext(language="klingon")) == "hinglish"


def run(fake_models, replies, *said, **context):
    fake_models["chat"].invoke.side_effect = [turn_message(reply, intent="comfort", language="hinglish") for reply in replies]
    result = build_graph().invoke(state(*said), context=TurnContext(**context))
    prompts = [call.args[0][0].content for call in fake_models["chat"].invoke.call_args_list]
    return result, prompts


def test_a_retry_keeps_the_language_the_review_held_the_draft_to(fake_models):
    result, prompts = run(fake_models, ["आज का दिन लंबा था।", "Haan, din kaafi lamba tha. Aaram se baitho ab."],
                          "Aaj bahut thak gaya yaar")
    assert len(prompts) == 2 and {directive(prompt) for prompt in prompts} == {"hinglish"}
    assert "don't switch to Devanagari" in prompts[1]
    assert result["messages"][-1].content.startswith("Haan, din kaafi lamba tha")


def test_the_review_follows_the_language_a_game_settled(fake_models):
    cue = "[From the game, not the user: it's your turn to react to the dare.]"
    draft = "वाह, क्या बात है!"
    result, prompts = run(fake_models, [draft], cue, language="hindi")
    assert len(prompts) == 1 and result["messages"][-1].content == draft
    # Read from the cue alone, the same draft is held to English and sent back.
    fake_models["chat"].invoke.reset_mock()
    _, prompts = run(fake_models, [draft, "Wow, what a dare!"], cue)
    assert len(prompts) == 2 and directive(prompts[0]) == "english"


def test_the_stand_in_reply_speaks_the_turns_language():
    runtime = SimpleNamespace(context=TurnContext(preferred_language="english"))
    text = fallback(state("Aaj bahut thak gaya yaar", AIMessage("Kya hua?"), "hmm"), runtime)["messages"][-1].content
    assert text == "Haan yaar, aaram se bol. Aaj bas sunte hain."
    runtime = SimpleNamespace(context=TurnContext(language="english"))
    assert fallback(state("Aaj bahut thak gaya yaar"), runtime)["messages"][-1].content.startswith("I'm here with you")


def test_the_crisis_reply_speaks_the_turns_language():
    for said, preference, name in [(("Mujhe kuch theek nahi lag raha", "hmm"), "english", "crisis_reply_hinglish"),
                                   (("I can't do this anymore",), "hindi", "crisis_reply"),
                                   (("मुझसे अब नहीं होगा",), "english", "crisis_reply_hindi")]:
        reply = crisis_reply(state(*said), SimpleNamespace(context=TurnContext(preferred_language=preference)))
        assert reply["messages"][-1].content == render_prompt(name, helpline=settings.helpline), said


# --- Through the API -------------------------------------------------------------------------

@pytest.fixture
def settled(monkeypatch):
    """The `language` each chat turn was given by its caller (None when it follows the user)."""
    seen, original = [], chat.invoke_graph

    async def recording(graph, messages, character, voice_requested, thread_id, context):
        seen.append(context.language)
        return await original(graph, messages, character, voice_requested, thread_id, context)

    monkeypatch.setattr(chat, "invoke_graph", recording)
    return seen


def test_a_chat_follows_the_user_and_never_changes_the_saved_preference(local_client, fake_models, settled):
    lines = iter(["That sounds like a full day.", "Achha, din kaafi bhaari tha phir.", "Rest sounds right after that.",
                  "Sure, whenever you feel like it.", "Theek hai, aise hi baat karte hain.", "Haan, main yahin hoon.",
                  "Bilkul, ab aise hi sahi."])
    fake_models["chat"].invoke.side_effect = lambda messages: turn_message(next(lines), intent="casual", emotion="neutral")
    with local_client() as client:
        assert client.put("/profile", json=profile("hinglish")).status_code == 200
        for message, language in [("How was your day?", "english"), ("Aaj mera din kaafi stressful tha.", "hinglish"),
                                  ("I think I just need some rest.", "english"), ("ok", "english"),
                                  ("Hinglish mein baat karo", "hinglish"), ("👍", "hinglish"),
                                  ("Please reply in Hindi", "hindi")]:
            assert client.post("/chat", json={"persona": "aarav", "message": message}).status_code == 200
            assert directive(fake_models["chat"].invoke.call_args.args[0][0].content) == language, message
        assert client.get("/profile").json()["preferred_language"] == "hinglish"
    assert set(settled) == {None}


@pytest.mark.parametrize("extra", [{"content_language": "hinglish"}, {"language": "hindi"},
                                   {"quiz": {"category": "movie", "content_language": "english"}}])
def test_a_client_cannot_choose_a_matchs_content_language(local_client, extra):
    """Only the signed-in account's saved preference sets it: request bodies refuse fields they don't name."""
    body = {"game": "quiz-battle", "opponents": [{"companion": "aarav"}], "difficulty": "standard",
            "request_id": uuid4().hex, **extra}
    with local_client() as client:
        response = client.post("/games/matches", json=body)
        assert (response.status_code, response.json()["code"]) == (422, "validation_error")
        assert client.get("/games/matches").json()["items"] == []


def test_a_voice_note_is_answered_in_the_language_it_was_spoken_in(local_client, fake_models, monkeypatch, settled,
                                                                     speech_on):
    """Transcription gets no language hint, so the transcript is the user's message like any other: the reply
    and its audio follow what was said, a brief note continues the last language, and the preference stays."""
    notes = [("I had such a long day at work.", "english", "That sounds like a lot. What made it so long?"),
             ("Aaj office mein bahut kaam tha yaar.", "hinglish", "Achha, aaj kaafi bhaari din tha phir. Thoda aaram kar lo."),
             ("आज ऑफिस में बहुत काम था।", "hindi", "ओह, इतना काम सच में थका देता है। सबसे भारी क्या लगा?"),
             ("hmm", "hindi", "मैं यहीं हूँ, आराम से बताओ।")]
    monkeypatch.setattr(chat, "transcribe", AsyncMock(side_effect=[said for said, _, _ in notes]))
    speak = AsyncMock(return_value=b"mp3")
    monkeypatch.setattr(chat, "synthesize", speak)
    monkeypatch.setattr("app.graph.nodes.voice_decision.random.random", lambda: 0.0)
    with local_client() as client:
        assert client.put("/profile", json=profile("english")).status_code == 200
        for said, language, reply in notes:
            fake_models["chat"].invoke.return_value = turn_message(reply, language=language)
            spoken = speak.await_count
            response = client.post("/chat/voice", data={"persona": "aarav"},
                                   files={"audio": ("note.webm", b"recorded-audio", "audio/webm")})
            assert response.status_code == 200, response.text
            assert (response.json()["transcript"], response.json()["reply"]) == (said, reply)
            assert directive(fake_models["chat"].invoke.call_args.args[0][0].content) == language, said
            # Whether a reply is spoken is the voice decision's call; any audio is this turn's reply.
            assert bool(response.json()["audio_b64"]) is (speak.await_count > spoken)
            if speak.await_count > spoken:
                assert speak.await_args.args[0] == reply
        assert client.get("/profile").json()["preferred_language"] == "english"
    # The English, Hinglish and Hindi replies were each spoken, by the same voice.
    assert [call.args[0] for call in speak.await_args_list][:3] == [reply for _, _, reply in notes[:3]]
    assert {call.args[1] for call in speak.await_args_list} == {CHARACTERS["aarav"].voice_id}
    assert set(settled) == {None}


def ludo(client, *companions):
    response = client.post("/games/matches", json={
        "game": "ludo", "opponents": [{"companion": key} for key in companions], "difficulty": "easy",
        "first": "human", "request_id": uuid4().hex})
    assert response.status_code == 201, response.text
    return response.json()


def test_everyone_at_a_table_answers_in_the_language_the_user_writes(local_client, fake_models, settled):
    prompts = []

    def answer(messages):
        prompts.append(messages[0].content)
        name = next(c.name for c in CHARACTERS.values() if f"You are {c.name}, " in messages[0].content)
        return turn_message(f"{name} speaking.", intent="casual", emotion="neutral", intensity=.2)

    fake_models["chat"].invoke.side_effect = answer
    history = []
    with local_client() as client:
        client.put("/profile", json=profile("english"))
        match = ludo(client, "aarav", "maa")
        for message, language in [("Aaj tum dono kya soch rahe ho?", "hinglish"), ("ok", "hinglish"),
                                  ("Who is winning right now?", "english")]:
            prompts.clear()
            response = client.post(f"/games/matches/{match['id']}/chat", json={
                "message": message, "turn_id": uuid4().hex, "history": history, "everyone": True})
            assert response.status_code == 200, response.text
            assert prompts and {directive(prompt) for prompt in prompts} == {language}, message
            history.append({"id": uuid4().hex, "role": "user", "text": message})
            history += [{"id": uuid4().hex, "role": "assistant", "speaker": item["companion"], "text": item["text"]}
                        for item in response.json()["replies"]]
    assert set(settled) == {None}, "table talk follows the user, like any chat"


def test_a_games_own_line_uses_the_language_the_game_settled(local_client, fake_models, settled, monkeypatch):
    monkeypatch.setattr(game_service, "new_rng", lambda: Random(7))
    monkeypatch.setattr(game_service.settings, "rate_limits_enabled", False)
    truth_or_dare._writing.clear()
    fake_models["chat"].invoke.return_value = turn_message("Sach bolna padega ab, koi bahana nahi!", intent="casual")
    with local_client() as client:
        client.put("/profile", json=profile("english"))
        match = tod.turn_for(client, tod.create(client, "aarav"), tod.FIRST, "truth")
        match = tod.move(client, match, {"type": "challenge", "text": "Sach batao, aakhri baar kab roye the?"})
        tod.spoken(client, match)
    # The user's own words set the table's language, and the game hands it to the graph rather than leaving
    # the graph to read it again from the game's cue.
    assert settled == ["hinglish"]
    assert directive(fake_models["chat"].invoke.call_args.args[0][0].content) == "hinglish"
