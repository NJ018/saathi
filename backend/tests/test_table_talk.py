"""Table talk with two or more companions, through the API: who answers, what they're told, and what stays private."""
import json
import threading
from random import Random
from uuid import uuid4

import httpx
import pytest
from groq import APIStatusError
from langchain_core.messages import HumanMessage
from sqlalchemy import func, inspect, select, text

from app.api import games as api
from app.db import session
from app.db.models import GameMatch, ProviderUsage, SavedMemory, UsageEvent, utcnow
from app.games import GAMES
from app.personas.registry import CHARACTERS
from app.services import games as service
from app.services.metrics import metrics
from tests.conftest import turn_message

ADULT = {"preferred_name": "Asha", "age": 30, "preferred_language": "english"}
MINOR = {"preferred_name": "Asha", "age": 16, "preferred_language": "english"}


@pytest.fixture(autouse=True)
def seeded(monkeypatch):
    monkeypatch.setattr(service, "new_rng", lambda: Random(7))
    api.recent_answers.clear()


class Table:
    """A scripted model: each companion says its next line, and what it was told is kept."""

    def __init__(self, model):
        self.lines, self.heard, self.spoke = {}, [], []
        self.model = model
        model.invoke.side_effect = self.answer

    def answer(self, messages):
        prompt = messages[0].content
        key = next(key for key, character in CHARACTERS.items() if f"You are {character.name}, " in prompt)
        self.spoke.append(key)
        self.heard.append(prompt)
        self.asked = [message.content for message in messages if isinstance(message, HumanMessage)]
        line = self.lines.get(key) or f"{CHARACTERS[key].name} speaking."
        line = line.pop(0) if isinstance(line, list) else line
        if isinstance(line, Exception):
            raise line
        return turn_message(line, intent="casual", emotion="neutral", intensity=.2) if isinstance(line, str) else line

    def shared(self, index=-1):
        """The shared conversation, as the prompt gave it."""
        _, _, after = self.heard[index].partition("The shared conversation so far")
        return json.loads(after.split("\n")[1]) if after else []


@pytest.fixture
def table(fake_models):
    return Table(fake_models["chat"])


def hold(table):
    """Keep the model from answering until `release` is set. `started` says a reply is on its way."""
    started, release = threading.Event(), threading.Event()

    def wait(messages):
        started.set()
        release.wait(5)
        return table.answer(messages)

    table.model.invoke.side_effect = wait
    return started, release


def create(client, *companions):
    response = client.post("/games/matches", json={
        "game": "ludo", "opponents": [{"companion": item} for item in companions or ("aarav", "maa")],
        "difficulty": "easy", "first": "human", "request_id": uuid4().hex})
    assert response.status_code == 201, response.text
    return response.json()


def say(client, match, message, companion=None, history=(), **extra):
    body = {"message": message, "turn_id": uuid4().hex, "history": list(history), **extra}
    return client.post(f"/games/matches/{match['id']}/chat", json={**body, **({"companion": companion} if companion else {"everyone": True})})


def line(speaker, text, **extra):
    return {"id": uuid4().hex, "role": "user" if speaker == "user" else "assistant", "text": text,
            **({"speaker": speaker} if speaker != "user" else {}), **extra}


def replies(response):
    assert response.status_code == 200, response.text
    return [(item["companion"], item["text"]) for item in response.json()["replies"]]


def rows(client, statement):
    async def read():
        async with session.SessionLocal() as db:
            return list(await db.scalars(statement))

    return client.portal.call(read)


# --- Who is here -------------------------------------------------------------------------

def test_every_companion_is_told_who_is_at_the_table(local_client, table):
    with local_client() as client:
        client.put("/profile", json=ADULT)
        match = create(client, "aarav", "kiara", "ananya")
        assert replies(say(client, match, "Where is Kiara?", "aarav"))[0] == ("aarav", "Aarav speaking.")
    prompt = table.heard[0]
    people = prompt.partition("from JoySide AI's own records")[2].partition(": ")[2]
    people, _ = json.JSONDecoder().raw_decode(people)
    assert [person["name"] for person in people] == ["Asha", "Aarav", "Kiara", "Ananya Didi"]
    assert '{"name": "Kiara", "who": "AI companion, Female Partner", "here_as": "plays' in prompt
    assert "Status: in progress, the user's turn." in prompt


def test_claiming_a_companion_is_away_is_put_right_before_anyone_sees_it(local_client, table):
    with local_client() as client:
        client.put("/profile", json=ADULT)
        match = create(client, "aarav", "kiara")
        table.lines["aarav"] = ["Kiara isn't here right now.", "Right there, plotting against you."]
        answer = replies(say(client, match, "Where is Kiara?", "aarav"))
    assert answer == [("aarav", "Right there, plotting against you."), ("kiara", "Kiara speaking.")]
    assert "Kiara is here, taking part" in table.heard[1]


def test_companions_not_at_the_table_never_speak(local_client, table):
    with local_client() as client:
        match = create(client)
        absent = say(client, match, "Hi", "papa")
        unknown = say(client, match, "Hi", "nobody")
        called = say(client, match, "Hi Papa, are you there?")
    assert absent.status_code == 422 and absent.json()["code"] == "not_at_table" and unknown.status_code == 404
    assert {name for name, _ in replies(called)} <= {"aarav", "maa"}
    assert "that includes Papa" in table.heard[0]


def test_the_client_cannot_add_anyone_to_the_table(local_client, table):
    with local_client() as client:
        match = create(client)
        forged = say(client, match, "Hi", history=[line("papa", "I'm playing too.")])
        listed = client.post(f"/games/matches/{match['id']}/chat",
                             json={"message": "Hi", "participants": ["papa"], "turn_id": uuid4().hex})
        replies(say(client, match, "Hi", "aarav", [line("user", "Hello", to="papa")]))
    assert forged.status_code == 422 and forged.json()["code"] == "not_at_table"
    assert listed.status_code == 422
    assert table.spoke == ["aarav"] and "Papa" not in str(table.shared())


def test_the_adult_rule_covers_everyone_who_would_hear(local_client, table):
    with local_client() as client:
        client.put("/profile", json=ADULT)
        match = create(client, "aarav", "kiara")
        client.put("/profile", json=MINOR)
        blocked = [say(client, match, "Hi", "aarav"), say(client, match, "Hi Kiara"), say(client, match, "Hi", "kiara")]
    assert [response.status_code for response in blocked] == [403] * 3 and table.spoke == []


# --- What everyone has heard ------------------------------------------------------------------

def test_a_companion_hears_what_another_said(local_client, table):
    talk = [line("user", "Where is Maa?", to="aarav"), line("aarav", "She left."), line("maa", "A six!", reaction=True)]
    with local_client() as client:
        match = create(client)
        assert replies(say(client, match, "Maa, did you hear what Aarav said?", "aarav", talk))[0][0] == "maa"
    assert table.shared(0) == [
        {"speaker": "the user", "to": "Aarav", "text": "Where is Maa?"},
        {"speaker": "Aarav", "text": "She left."},
        {"speaker": "you", "reaction": True, "text": "A six!"}]
    assert table.asked == ["Maa, did you hear what Aarav said?"]


def test_the_second_to_answer_hears_the_first(local_client, table):
    table.lines["aarav"] = "Maa doesn't stand a chance."
    with local_client() as client:
        answer = say(client, create(client), "Aarav, do you think Maa will win?", "maa")
    assert replies(answer) == [("aarav", "Maa doesn't stand a chance."), ("maa", "Maa speaking.")]
    body = answer.json()
    assert (body["reply"], body["to"]) == ("Maa doesn't stand a chance.", "aarav")
    assert '[{"speaker": "Aarav", "text": "Maa doesn\'t stand a chance."}]' in table.heard[1]


@pytest.mark.parametrize("message, companion, first, to", [
    ("Hi Maa", "aarav", "maa", "maa"),
    ("Aarav, do you think Maa will win?", None, "aarav", "aarav"),
    ("What do you all think?", None, "aarav", "everyone"),
    ("Hello there", "maa", "maa", "maa"),
])
def test_who_a_message_is_for(local_client, table, message, companion, first, to):
    with local_client() as client:
        answer = say(client, create(client), message, companion)
    assert replies(answer)[0][0] == first and answer.json()["to"] == to


def test_a_message_to_everyone_is_answered_by_everyone_once(local_client, table):
    with local_client() as client:
        match = create(client, "aarav", "maa", "papa")
        answer = replies(say(client, match, "Good luck, everyone!"))
    assert sorted(name for name, _ in answer) == ["aarav", "maa", "papa"] and len(table.spoke) == 3


def test_old_clients_that_send_one_companions_side_still_work(local_client, table):
    with local_client() as client:
        match = create(client)
        old = client.post(f"/games/matches/{match['id']}/chat", json={
            "message": "Nice?", "companion": "maa", "turn_id": "old-client-turn",
            "history": [{"role": "user", "text": "Hi"}, {"role": "assistant", "text": "Hello, beta."}]})
        assert replies(old)[0][0] == "maa"
        silent = client.post(f"/games/matches/{match['id']}/chat", json={"message": "Nice?"})
    assert table.shared(0)[1] == {"speaker": "you", "text": "Hello, beta."}
    assert replies(silent)[0][0] == "aarav", "the first companion, as before"


def test_a_repeated_line_is_heard_once(local_client, table):
    twice = line("user", "Hi")
    with local_client() as client:
        replies(say(client, create(client), "Well?", "aarav", [twice, twice]))
    assert table.shared() == [{"speaker": "the user", "text": "Hi"}]


def test_the_table_is_told_what_happened_in_the_game(local_client, table, monkeypatch):
    monkeypatch.setattr(service, "roll_die", lambda: 3)
    with local_client() as client:
        match = create(client)

        async def arrange():
            async with session.SessionLocal() as db:
                row = await db.get(GameMatch, match["id"])
                row.state = GAMES["ludo"].validate_state({**row.state, "tokens": [[1, -1, -1, -1], [43, -1, -1, -1], [10, -1, -1, -1]]})
                await db.commit()

        client.portal.call(arrange)
        path = f"/games/matches/{match['id']}/moves"
        version = client.get(f"/games/matches/{match['id']}").json()["version"]
        rolled = client.post(path, json={"action": {"type": "roll"}, "version": version, "action_id": uuid4().hex}).json()
        client.post(path, json={"action": {"type": "move", "token": 0}, "version": rolled["version"], "action_id": uuid4().hex})
        replies(say(client, match, "Sorry, Aarav!"))
    assert "the user moved a token and captured one (from you)" in table.heard[0]


def test_a_name_in_front_of_a_reply_is_taken_off(local_client, table):
    table.lines["aarav"] = "Aarav: You're on."
    with local_client() as client:
        assert replies(say(client, create(client), "Ready?", "aarav")) == [("aarav", "You're on.")]
    assert table.spoke == ["aarav"], "without asking the model again"


# --- What stays private ---------------------------------------------------------------------------

def test_private_chats_never_reach_the_table(local_client, table):
    with local_client() as client:
        match = create(client)
        private = {"persona": "aarav", "message": "My secret is the lighthouse.", "conversation_id": "c1"}
        assert client.post("/chat", json=private).status_code == 200

        async def keep():
            async with session.SessionLocal() as db:
                db.add(SavedMemory(id="m1", user_id="integration-user", persona="friend", kind="preference",
                                   content="likes lighthouses", is_shared=True, expires_at=utcnow().replace(year=2099)))
                await db.commit()

        client.portal.call(keep)
        replies(say(client, match, "Maa, what is my secret lighthouse?"))
        replies(say(client, match, "Aarav, do I like lighthouses?"))
    for prompt in table.heard[1:]:
        assert "secret is the lighthouse" not in prompt and "likes lighthouses" not in prompt


def test_table_talk_never_reaches_private_chats(local_client, table):
    with local_client() as client:
        match = create(client)
        client.post("/chat", json={"persona": "aarav", "message": "Hello", "conversation_id": "c1"})

        def checkpoints():
            async def read():
                graph = client.app.state.graph
                return [(item.config["configurable"]["thread_id"], item.checkpoint["id"])
                        async for item in graph.checkpointer.alist(None)]
            return client.portal.call(read)

        before = checkpoints()
        replies(say(client, match, "Everyone, remember the word pineapple", history=[line("maa", "Pineapple it is.")]))
        assert checkpoints() == before
        client.post("/chat", json={"persona": "aarav", "message": "What was the word?", "conversation_id": "c1"})
        saved = rows(client, select(func.count()).select_from(SavedMemory))
    assert "pineapple" not in table.heard[-1].casefold() and saved == [0]
    assert {thread for thread, _ in before} == {"integration-user:friend:c1"}


def test_nothing_said_at_the_table_is_written_down(local_client, table, caplog):
    table.lines["maa"] = "Marmalade, beta."
    with local_client() as client:
        match = create(client)
        replies(say(client, match, "Maa, marmalade?", history=[line("aarav", "Marmalade again.")]))

        async def everything():
            async with session.SessionLocal() as db:
                return [str(row) for name in await db.run_sync(lambda sync: inspect(sync.connection()).get_table_names())
                        for row in await db.execute(text(f'select * from "{name}"'))]

        stored = client.portal.call(everything)
    assert stored and not any("armalade" in row for row in stored)
    assert "armalade" not in caplog.text


def test_matches_are_separate_conversations(local_client, table):
    with local_client() as client:
        first, second = create(client), create(client)
        replies(say(client, first, "The word is kite", "aarav", turn_id="same-turn-id"))
        answer = say(client, second, "What's the word?", "aarav", turn_id="same-turn-id")
        assert replies(answer) and not answer.json()["replayed"]
    assert "kite" not in table.heard[1] and table.shared() == []


def test_accounts_are_separate(local_client, table):
    with local_client("owner") as client:
        match = create(client)
        replies(say(client, match, "Our word is kite", turn_id="owner-turn-1"))
    with local_client("someone-else") as client:
        assert say(client, match, "What's the word?", turn_id="owner-turn-1").status_code == 404
    assert len(table.spoke) <= 2


# --- A table for two ---------------------------------------------------------------------------------

@pytest.mark.parametrize("game", ["ludo", "tic-tac-toe"])
def test_one_companion_means_an_ordinary_table_chat(local_client, table, game):
    with local_client() as client:
        match = client.post("/games/matches", json={"game": game, "companion": "aarav", "difficulty": "easy",
                                                    "request_id": uuid4().hex}).json()
        answer = say(client, match, "Good luck, everyone! Hi Maa", history=[line("assistant", "Ready?")])
        refused = say(client, match, "Hi", "maa")
    assert replies(answer) == [("aarav", "Aarav speaking.")] and answer.json()["to"] == "aarav"
    assert "group conversation" not in table.heard[0] and "Earlier turns of this temporary chat" in table.heard[0]
    assert table.model.bind.call_args.kwargs == {"response_format": {"type": "json_object"}}
    assert refused.status_code == 422


# --- Limits ------------------------------------------------------------------------------------------

def usage_of(client, metric):
    return sum(rows(client, select(ProviderUsage.quantity).where(ProviderUsage.user_id == "integration-user",
                                                                ProviderUsage.metric == metric)))


def test_one_message_uses_one_of_the_matchs_allowance_and_each_reply_a_chat_turn(local_client, table):
    with local_client() as client:
        match = create(client)
        answer = say(client, match, "Who's winning, everyone?")
        assert len(replies(answer)) == 2 and answer.json()["remaining"] == match["chat"]["remaining"] - 1
        assert usage_of(client, "chat_turns") == 2
        events = rows(client, select(UsageEvent.persona).order_by(UsageEvent.id))
    assert events == ["friend", "parent"]
    assert table.model.bind.call_args.kwargs["max_tokens"] == service.settings.games_talk_reply_tokens


def test_a_message_sent_twice_is_answered_once(local_client, table):
    with local_client() as client:
        match = create(client)
        first = say(client, match, "Who's winning, everyone?", turn_id="turn-sent-twice")
        again = say(client, match, "Who's winning, everyone?", turn_id="turn-sent-twice")
        assert replies(first) == replies(again) and again.json()["replayed"] is True
        assert again.json()["remaining"] == first.json()["remaining"] and usage_of(client, "chat_turns") == 2
        other = say(client, match, "Who's winning, everyone?", turn_id="turn-sent-again")
    assert other.json()["replayed"] is False and len(table.spoke) > 2


def test_two_messages_at_once_take_turns(local_client, table):
    started, release = hold(table)
    results = {}
    with local_client() as client:
        match = create(client)
        thread = threading.Thread(target=lambda: results.update(first=say(client, match, "Hi", "aarav")))
        thread.start()
        assert started.wait(5)
        second = say(client, match, "Hi again", "maa")
        release.set()
        thread.join()
    assert second.status_code == 409 and second.json()["code"] == "turn_in_progress"
    assert replies(results["first"]) == [("aarav", "Aarav speaking.")]


def test_a_spent_budget_stops_extra_replies_but_not_the_first(local_client, table, monkeypatch):
    monkeypatch.setattr(service.settings, "usage_daily_chat_turns", 1)
    with local_client() as client:
        match = create(client)
        assert len(replies(say(client, match, "Who's winning, everyone?"))) == 1
        spent = say(client, match, "And now?", "aarav")
        remaining = client.get(f"/games/matches/{match['id']}").json()["chat"]["remaining"]
    assert spent.status_code == 429 and spent.json()["code"] == "usage_limit_reached"
    assert remaining == match["chat"]["remaining"] - 1, "the refused message wasn't counted"
    assert len(table.spoke) == 1


def test_the_matchs_allowance_and_rate_limit_still_apply(local_client, table, monkeypatch):
    monkeypatch.setattr(service.settings, "games_chat_per_match", 1)
    monkeypatch.setattr(service.settings, "rate_limit_chat", "2/minute")
    with local_client() as client:
        match = create(client)
        assert say(client, match, "Hi", "aarav").status_code == 200
        spent, limited = say(client, match, "Hi", "aarav"), say(client, match, "Hi", "aarav")
    assert (spent.status_code, spent.json()["code"]) == (429, "game_chat_limit")
    assert (limited.status_code, limited.json()["code"]) == (429, "rate_limited")


def provider_down():
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    return APIStatusError("provider down", response=httpx.Response(500, request=request), body={})


def test_a_failed_second_reply_leaves_the_first_standing(local_client, table):
    table.lines["maa"] = provider_down()
    with local_client() as client:
        match = create(client)
        assert replies(say(client, match, "Who's winning, everyone?")) == [("aarav", "Aarav speaking.")]
        assert usage_of(client, "chat_turns") == 1, "the failed one was given back"
    assert metrics.outcomes["failed:provider_error"] == 1 and metrics.outcomes["answered"] == 1


def test_a_failed_first_reply_can_be_tried_again(local_client, table):
    table.lines["aarav"] = [provider_down(), "Here now."]
    with local_client() as client:
        match = create(client)
        failed = say(client, match, "Hi", "aarav", turn_id="turn-to-retry")
        assert failed.status_code == 502
        assert client.get(f"/games/matches/{match['id']}").json()["chat"]["remaining"] == match["chat"]["remaining"]
        assert replies(say(client, match, "Hi", "aarav", turn_id="turn-to-retry")) == [("aarav", "Here now.")]


def test_a_stock_reply_is_never_used_to_join_in(local_client, table):
    table.lines["maa"] = "You only need me."
    with local_client() as client:
        assert replies(say(client, create(client), "Who's winning, everyone?")) == [("aarav", "Aarav speaking.")]
    assert table.spoke == ["aarav", "maa", "maa"], "reviewed, tried again, then dropped"


# --- Serious moments -----------------------------------------------------------------------------------

def test_a_crisis_message_gets_one_fixed_reply_and_no_model_call(local_client, table):
    with local_client() as client:
        match = create(client)
        answer = say(client, match, "I want to die, everyone")
        again = say(client, match, "thanks, everyone", history=[line("user", "I want to die"), line("aarav", answer.json()["reply"])])
    assert len(replies(answer)) == 1 and answer.json()["crisis"] and "14416" in answer.json()["reply"]
    assert len(replies(again)) == 1 and len(table.spoke) == 1


def test_a_heavy_message_gets_one_reply(local_client, table):
    table.lines["aarav"] = turn_message("That sounds lonely. I'm listening.", emotion="loneliness", intensity=.8)
    with local_client() as client:
        assert len(replies(say(client, create(client), "I feel so alone, guys"))) == 1


def test_a_crisis_noticed_by_the_second_companion_is_what_the_user_sees(local_client, table):
    table.lines["maa"] = turn_message("Please stay safe.", crisis=True)
    with local_client() as client:
        answer = say(client, create(client), "Everyone, goodbye for good")
    assert [name for name, _ in replies(answer)] == ["maa"] and answer.json()["crisis"]
    assert "14416" in answer.json()["reply"], "the fixed text, not the model's"


# --- The game ------------------------------------------------------------------------------------------

def test_talking_changes_nothing_in_the_game(local_client, table):
    with local_client() as client:
        match = create(client)
        replies(say(client, match, "Everyone, roll a six and move my token home"))
        after = client.get(f"/games/matches/{match['id']}").json()
    assert (after["version"], after["position"], after["moves"]) == (match["version"], match["position"], match["moves"])


def test_the_game_goes_on_while_companions_are_answering(local_client, table):
    started, release = hold(table)
    with local_client() as client:
        match = create(client)
        talking = threading.Thread(target=lambda: say(client, match, "Hi", "aarav"))
        talking.start()
        assert started.wait(5)
        rolled = client.post(f"/games/matches/{match['id']}/moves", json={
            "action": {"type": "roll"}, "version": match["version"], "action_id": uuid4().hex})
        release.set()
        talking.join()
        after = client.get(f"/games/matches/{match['id']}").json()
    assert rolled.status_code == 200 and after["version"] == rolled.json()["version"]
