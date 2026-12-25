"""Which saved details a companion's turn gets, and the wordings that keep a message from being saved.

Deterministic matching in English, Roman Hinglish and Hindi, the candidate window, style details, isolation
between companions and conversation types, and the "forget" line. Fake models only, no network, synthetic text."""
import re
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from app.db import session
from app.db.memory import retrieve, valid_quote
from app.db.models import SavedMemory, utcnow
from app.memory_text import Message, meaningful, opted_out, same_word, tokens
from tests.conftest import turn_message
from tests.test_diary_discuss import discuss as discuss_diary
from tests.test_memory_lane_api import ADULT, MEERA, MINOR, create
from tests.test_moods_discuss import discuss as discuss_mood
from tests.test_relax_talk import begin, talk

INTERVIEW = "I have a job interview on Friday"
FORGET_LINE = "If the user is asking you to forget something or not to remember it"
APP = Path(__file__).resolve().parents[1] / "app"


def prompt(fake_models) -> str:
    return fake_models["chat"].invoke.call_args.args[0][0].content


def add(client, quote, persona="meera", kind="preference", shared=False, kept=False, days_ago=0, edited=None):
    created = utcnow() - timedelta(days=days_ago)

    async def save():
        async with session.SessionLocal() as db:
            db.add(SavedMemory(id=uuid4().hex, user_id="integration-user", persona=persona, kind=kind, content=quote,
                               is_shared=shared, kept=kept, created_at=created, edited_at=edited,
                               expires_at=utcnow() + timedelta(days=60)))
            await db.commit()
    client.portal.call(save)


def recall(client, message, persona="meera", exclude=()):
    async def read():
        async with session.SessionLocal() as db:
            return await retrieve(db, "integration-user", persona, message, exclude)
    return client.portal.call(read)


def quotes(notes):
    return [item["quote"] for item in notes]


# Words -------------------------------------------------------------------------------------------------

def test_hindi_words_keep_their_vowel_signs_and_split_at_the_danda():
    assert meaningful(tokens("मेरी परीक्षा अगले हफ्ते है।")) == ["परीक्षा"]
    assert tokens("परीक्षा।तैयारी॥") == ["परीक्षा", "तैयारी"]
    assert tokens("क्\u200dष") == tokens("क्ष")            # zero-width joiners don't change a word
    assert tokens("ＩＮＴＥＲＶＩＥＷ, Interview") == ["interview", "interview"]


@pytest.mark.parametrize("a,b,expected", [
    ("interview", "interviews", True), ("watercolour", "watercolours", True), ("परीक्षा", "परीक्षाओं", True),
    ("exam", "exams", True), ("prepare", "preparation", True), ("taiyari", "taiyari", True),
    ("job", "jobs", False), ("cat", "catch", False), ("cook", "cool", False), ("guitar", "tabla", False),
])
def test_two_words_match_when_equal_or_sharing_a_long_enough_prefix(a, b, expected):
    assert same_word(a, b) is expected and same_word(b, a) is expected


@pytest.mark.parametrize("message,detail", [
    ("that's next to impossible", "My interview is next week"),
    ("I want pizza tonight", "I want to learn guitar"),
    ("mujhe kal kuch karna hai", "Mujhe kal exam dena hai"),
    ("मुझे आज कुछ करना है", "मुझे आज परीक्षा देनी है"),
    ("what should I cook tonight?", INTERVIEW),
])
def test_common_words_alone_never_make_a_detail_relevant(message, detail):
    assert Message(message).score(detail) == 0


@pytest.mark.parametrize("message", ["help me prepare", "taiyari kaise karun?", "मेरी तैयारी कैसे करूँ?",
                                     "exams are scary", "परीक्षाओं का डर", "my interviews"])
@pytest.mark.parametrize("detail", [INTERVIEW, "Mera interview Friday ko hai", "मेरा इंटरव्यू शुक्रवार को है"])
def test_a_short_word_table_links_the_three_languages(message, detail):
    assert Message(message).score(detail) >= 1


def test_a_phrase_counts_for_more_than_a_single_word():
    message = Message("my job interview is tomorrow")
    assert message.score(INTERVIEW) == 5                     # job, interview, and "job interview" in a row
    assert message.score("My interview is next week") == 1
    assert Message("Hinglish is fine with me").score("Hinglish is fine") == 5    # hinglish, fine, whole detail


# Choosing the notes ---------------------------------------------------------------------------------------

def test_an_unrelated_message_gets_only_style_details(local_client):
    with local_client() as client:
        add(client, INTERVIEW)
        add(client, "I enjoy watercolour painting")
        add(client, "Keep answers short", kind="style", days_ago=3)
        add(client, "Hinglish is fine", kind="style", days_ago=2)
        add(client, "Use my first name", kind="style", persona="friend", shared=True)
        assert quotes(recall(client, "what should I cook tonight?")) == ["Hinglish is fine", "Keep answers short"]
        assert quotes(recall(client, "what should I cook tonight?", persona="arjun")) == ["Use my first name"]


def test_the_detail_a_message_is_about_beats_newer_ones(local_client):
    with local_client() as client:
        add(client, INTERVIEW, days_ago=10)
        for number in range(6):
            add(client, f"I like hill station number {number}", days_ago=number)
        assert quotes(recall(client, "my job interview is tomorrow")) == [INTERVIEW]


def test_ties_go_to_own_then_kept_then_newer_details(local_client):
    with local_client() as client:
        add(client, "guitar strings from the old shop", kept=True, days_ago=9)
        add(client, "guitar lessons on Mondays", days_ago=1)
        add(client, "guitar tuning app", days_ago=5)
        add(client, "guitar for my cousin", persona="friend", shared=True, kept=True)
        assert quotes(recall(client, "guitar")) == ["guitar strings from the old shop", "guitar lessons on Mondays",
                                                     "guitar tuning app", "guitar for my cousin"]


def test_every_own_detail_and_the_newest_hundred_shared_ones_are_considered(local_client):
    with local_client() as client:
        add(client, "I want to learn tabla", days_ago=40)
        add(client, "I collect old stamps", persona="friend", shared=True, days_ago=30)
        for number in range(100):
            add(client, f"I like cricket ground {number}", persona="friend", shared=True, days_ago=number % 20)
        assert quotes(recall(client, "tabla classes near me")) == ["I want to learn tabla"]
        assert recall(client, "my stamps album") == [], "the 101st newest shared detail is outside the window"


def test_style_details_from_scopes_the_account_cant_use_never_appear(local_client):
    with local_client() as client:
        add(client, "Call me jaan", kind="style", persona="partner", shared=True)
        add(client, "Keep answers short", kind="style", persona="friend", shared=True)
        assert quotes(recall(client, "hello", persona="parent")) == ["Keep answers short", "Call me jaan"]
        assert quotes(recall(client, "hello", persona="parent", exclude=("partner", "aditya"))) == ["Keep answers short"]


def test_at_most_four_notes_with_two_style_details_at_most(local_client):
    with local_client() as client:
        for number in range(3):
            add(client, f"Style rule number {number}", kind="style", days_ago=number)
        for number in range(5):
            add(client, f"guitar practice plan {number}", days_ago=number)
        assert quotes(recall(client, "guitar")) == ["Style rule number 0", "Style rule number 1",
                                                     "guitar practice plan 0", "guitar practice plan 1"]


def test_a_note_says_when_the_user_reworded_it(local_client):
    edited = utcnow() - timedelta(hours=1)
    with local_client() as client:
        add(client, "I prefer morning walks", days_ago=20)
        add(client, "I prefer evening walks", days_ago=30, kept=True, edited=edited)
        reworded, plain = recall(client, "walks")          # the kept one first
    assert set(plain) == {"kind", "quote", "shared_from_another_companion", "noted_at"}
    assert plain["quote"] == "I prefer morning walks"
    assert reworded == {"kind": "preference", "quote": "I prefer evening walks", "shared_from_another_companion": False,
                      "noted_at": edited.isoformat(), "edited_by_user": True}


# The prompt --------------------------------------------------------------------------------------------------

def test_the_prompt_carries_the_latest_note_rule_and_a_style_detail_reaches_every_turn(local_client, fake_models):
    with local_client() as client:
        style = create(client, quote="Hinglish is fine", kind="style").json()
        detail = create(client, quote="I enjoy watercolour painting").json()
        assert client.post("/chat", json={**MEERA, "message": "what should I cook tonight?", "save_details": True}).status_code == 200
        text = prompt(fake_models)
        assert "Hinglish is fine" in text and "watercolour" not in text
        assert "If two notes conflict, follow the one with the latest noted_at." in text
        assert "Mention a note only when the user's message is about it" in text and FORGET_LINE not in text
        assert client.patch(f"/memories/{detail['id']}", json={**MEERA, "version": 1,
                                                               "quote": "I enjoy oil painting"}).status_code == 200
        assert client.post("/chat", json={**MEERA, "message": "Should I try painting outdoors?", "conversation_id": "b",
                                          "save_details": True}).status_code == 200
        text = prompt(fake_models)
        assert '"quote": "I enjoy oil painting"' in text and '"edited_by_user": true' in text
        assert style["kind"] == "style"


@pytest.mark.parametrize("message", ["Forget that I have a job interview on Friday", "yaad mat rakhna, I have a job interview on Friday",
                                     "भूल जाओ, I have a job interview on Friday"])
def test_asking_to_forget_deletes_nothing_saves_nothing_and_adds_one_line(local_client, fake_models, message):
    fake_models["chat"].invoke.return_value = turn_message("Okay.", memories=[{"kind": "event", "quote": INTERVIEW}])
    with local_client() as client:
        create(client, quote="I enjoy watercolour painting")
        assert client.post("/chat", json={**MEERA, "message": message, "save_details": True}).status_code == 200
        assert FORGET_LINE in prompt(fake_models)
        assert [item["quote"] for item in client.get("/memories", params=MEERA).json()] == ["I enjoy watercolour painting"]
        assert client.post("/chat", json={**MEERA, "message": message, "conversation_id": "off"}).status_code == 200
        assert FORGET_LINE in prompt(fake_models), "the line doesn't depend on saved details being on"


def test_a_reply_to_a_forget_request_is_marked_so_the_browser_can_link_to_saved_details(local_client, fake_models,
                                                                                         monkeypatch):
    from unittest.mock import AsyncMock
    from app.api import chat
    turn = "7c1d2e3f-4a5b-4c6d-8e7f-9a0b1c2d3e4f"
    with local_client() as client:
        plain = client.post("/chat", json={**MEERA, "message": "I always forget names"}).json()
        asked = client.post("/chat", json={**MEERA, "message": "yaad mat rakhna, I failed a test", "turn_id": turn,
                                           "conversation_id": "f"}).json()
        again = client.post("/chat", json={**MEERA, "message": "yaad mat rakhna, I failed a test", "turn_id": turn,
                                           "conversation_id": "f"}).json()
        crisis = client.post("/chat", json={**MEERA, "message": "Forget it, I want to die",
                                            "conversation_id": "c"}).json()
        monkeypatch.setattr(chat, "transcribe", AsyncMock(return_value="भूल जाओ, मैंने क्या कहा"))
        voice = client.post("/chat/voice", data={"persona": "meera", "voice_mode": "text", "conversation_id": "v"},
                            files={"audio": ("note.webm", b"voice", "audio/webm")}).json()
    assert plain["forget_request"] is False
    assert asked["forget_request"] is True and asked["replayed"] is False
    assert again["forget_request"] is True and again["replayed"] is True, "a replayed turn is marked the same way"
    assert crisis["crisis"] is True and crisis["forget_request"] is False
    assert voice["forget_request"] is True


# Wordings and the filter ------------------------------------------------------------------------------------

@pytest.mark.parametrize("prefix", [
    "Yaad mat rakhna,", "yaad na rakhna:", "mat yaad rakhna", "ise save mat karo:", "mat save karo",
    "याद मत रखना,", "मत याद रखना", "ये मत सेव करना:", "भूल जाना,", "भूल जाओ", "bhool jao,", "Forget this:",
    "forget that,", "Please don't save this:", "do not keep this:", "Don\u2019t remember this:",
    # caught before Phase C too
    "Don't remember this:", "Do not save:", "never remember", "नहीं याद रखना",
])
def test_every_way_of_saying_dont_remember_stops_capture(prefix):
    assert opted_out(f"{prefix} {INTERVIEW}") and not valid_quote(INTERVIEW, f"{prefix} {INTERVIEW}")


@pytest.mark.parametrize("message", ["I always forget names, and " + INTERVIEW, "mujhe yaad nahi, but " + INTERVIEW,
                                     "मन याद करता है, " + INTERVIEW])
def test_saying_you_forgot_something_isnt_asking_to_be_forgotten(message):
    assert not opted_out(message) and valid_quote(INTERVIEW, message)


def test_an_opt_out_in_chat_stops_the_explicit_remember_path_too(local_client, fake_models):
    with local_client() as client:
        assert client.post("/chat", json={**MEERA, "message": "Yaad mat rakhna. Remember that I want to learn guitar",
                                          "save_details": True}).status_code == 200
        assert client.get("/memories", params=MEERA).json() == []


@pytest.mark.parametrize("quote", ["I take dawai every morning", "Meri bimari theek ho rahi hai", "Hamara rishta acha hai",
                                   "akelapan lagta hai shaam ko", "My OTP is 4821", "Mera pata MG Road pe hai",
                                   "Dharm ke baare mein baat", "Thodi chinta hai exam ki", "Aaj udaas hoon"])
def test_roman_hinglish_forms_of_listed_words_are_refused(local_client, quote):
    assert not valid_quote(quote, quote)
    with local_client() as client:
        refused = create(client, quote=quote)
        assert refused.status_code == 422 and refused.json()["reason"] == "not_allowed"


def test_everyday_words_that_look_alike_are_still_allowed():
    for quote in ("Main roz gym jaati hoon", "I want to learn guitar", "I prefer grape juice"):
        assert valid_quote(quote, quote), quote


# Isolation ------------------------------------------------------------------------------------------------------

def test_only_the_companion_chat_reads_saved_details():
    sources = {str(path.relative_to(APP)): path.read_text() for path in APP.rglob("*.py") if "migrations" not in path.parts}
    readers = sorted(name for name, text in sources.items() if "SavedMemory" in text or "saved_memories" in text)
    assert readers == ["db/baseline.py", "db/memory.py", "db/models.py", "repositories/memories.py", "services/memories.py"]
    retrieving = re.compile(r"from app\.db\.memory import[^\n]*\bretrieve\b|\bmemory\.retrieve\b")
    assert sorted(name for name, text in sources.items() if retrieving.search(text)) == ["api/chat.py"]


def test_style_and_private_details_stay_with_their_companion(local_client, fake_models):
    with local_client() as client:
        assert client.put("/profile", json=ADULT).status_code == 200
        create(client, quote="Keep answers short", kind="style")
        create(client, quote=INTERVIEW, kind="event")
        create(client, persona="kiara", quote="Call me jaan", kind="style", shared=True)
        assert client.post("/chat", json={"persona": "arjun", "message": "my job interview is tomorrow",
                                          "save_details": True}).status_code == 200
        text = prompt(fake_models)
        assert "Keep answers short" not in text and INTERVIEW not in text and "Call me jaan" in text
        assert client.put("/profile", json=MINOR).status_code == 200
        assert client.post("/chat", json={"persona": "maa", "message": "hello", "save_details": True}).status_code == 200
        assert "Call me jaan" not in prompt(fake_models)


def test_diary_mood_and_relax_conversations_get_no_saved_details(local_client, fake_models):
    message = "Forget this. Help me prepare for my job interview on Friday"
    with local_client() as client:
        create(client, quote=INTERVIEW, kind="event", shared=True)
        create(client, quote="Keep answers short", kind="style", shared=True)
        discuss_diary(client, message=message)
        diary = prompt(fake_models)
        discuss_mood(client, message=message)
        mood = prompt(fake_models)
        talk(client, begin(client), message=message)
        relax = prompt(fake_models)
    for text in (diary, mood, relax):
        assert INTERVIEW not in text and "Keep answers short" not in text and FORGET_LINE not in text
