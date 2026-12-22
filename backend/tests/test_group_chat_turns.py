"""Sending to a group: one structured request, checked replies, leases, idempotency, budgets and safety.

The model is scripted: these tests say nothing about how well a real model writes group replies.
"""
import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from langchain_core.messages import AIMessage

from app.config import settings
from app.core.logging import JsonFormatter, TextFormatter, account_ref
from app.db import session
from app.db.models import ChatGroup, ChatGroupMemory, ChatGroupMessage, SavedMemory, utcnow
from app.graph.nodes.safety import crisis_text
from app.schemas.groups import MessageIn
from app.services import group_chat
from app.services.metrics import metrics

ADULT = {"preferred_name": "Asha", "age": 25}


def batch(*replies, crisis=False, memories=(), tokens=(900, 120)) -> AIMessage:
    """A model answer: replies as (character_id, message) pairs."""
    body = {"crisis": crisis, "responses": [{"character_id": key, "message": text} for key, text in replies],
            "memories": list(memories)}
    return AIMessage(json.dumps(body), usage_metadata={"input_tokens": tokens[0], "output_tokens": tokens[1],
                                                       "total_tokens": sum(tokens)})


@pytest.fixture
def group_models(monkeypatch):
    from app.graph import group_chat as graph
    model = Mock()
    model.bind.return_value = model
    model.invoke.return_value = batch(("maa", "Aaj ka din kaisa raha? Thodi der baith ke chai pee lo."))
    guard = Mock()
    guard.invoke.return_value = AIMessage("OK")
    monkeypatch.setattr(graph, "group_model", lambda: model)
    monkeypatch.setattr(graph, "group_guard_model", lambda: guard)
    return {"chat": model, "guard": guard}


def make_group(client, members=("maa", "papa"), **settings_patch) -> dict:
    made = client.post("/groups", json={"name": "Home", "members": list(members), "request_id": f"req-{uuid4().hex[:12]}"})
    assert made.status_code == 201, made.text
    group = made.json()
    if settings_patch:
        group = client.patch(f"/groups/{group['id']}", json={"revision": group["revision"], "settings": settings_patch}).json()
    return group


def send(client, group, text, turn_id=None, **overrides):
    latest = client.get(f"/groups/{group['id']}").json()
    body = {"text": text, "turn_id": turn_id or f"turn-{uuid4().hex[:12]}", "epoch": latest["epoch"],
            "base_seq": latest["last_seq"], **overrides}
    return client.post(f"/groups/{group['id']}/messages", json=body)


def prompt_of(model, call=-1) -> str:
    system, human = model.invoke.call_args_list[call].args[0]
    return system.content + "\n\n" + human.content


def stored(client, group_id):
    return client.get(f"/groups/{group_id}/messages", params={"limit": 100}).json()["items"]


def meter(client, metric):
    return next(item for item in client.get("/usage").json()["meters"] if item["metric"] == metric)["used"]


@contextmanager
def database(tmp_path):
    """The test's own database file, for changes the API can't make, such as a lease running out."""
    connection = sqlite3.connect(tmp_path / "app.db")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def stamp(moment) -> str:
    """A time as SQLAlchemy stores it in SQLite."""
    return moment.strftime("%Y-%m-%d %H:%M:%S.%f")


# --- One message, one request ------------------------------------------------------------------

def test_a_message_gets_checked_replies_from_one_request(local_client, group_models):
    group_models["chat"].invoke.return_value = batch(("maa", "Wah, interview achha gaya! Kaisa laga tumhe?"),
                                                     ("papa", "Shabash. Ab result ka intezaar aaram se karna."))
    with local_client() as client:
        group = make_group(client)
        response = send(client, group, "Aaj mera interview achha gaya!")
        assert response.status_code == 200, response.text
        body = response.json()
        assert [(item["sender"], item["companion"]) for item in body["messages"]] == [
            ("user", None), ("companion", "maa"), ("companion", "papa")]
        user, *replies = body["messages"]
        assert user["status"] == "answered" and all(reply["reply_to"] == user["id"] for reply in replies)
        assert [item["seq"] for item in body["messages"]] == [1, 2, 3]
        assert body["group"]["unread"] == 2 and body["group"]["generating"] is False
        assert group_models["chat"].invoke.call_count == 1 and group_models["guard"].invoke.call_count == 0
        assert group_models["chat"].bind.call_args.kwargs == {"response_format": {"type": "json_object"}}
        assert [item["text"] for item in stored(client, group["id"])][1:] == [reply["text"] for reply in replies]
        assert meter(client, "chat_turns") == 1 and meter(client, "chat_tokens") == 1020
        numbers = metrics.snapshot()
        assert numbers["routes"] == {"group": 1} and numbers["outcomes"] == {"answered": 1}


def test_opening_groups_and_reading_messages_never_calls_a_model(local_client, group_models):
    with local_client() as client:
        group = make_group(client)
        client.get("/groups")
        client.get(f"/groups/{group['id']}/messages")
        client.post(f"/groups/{group['id']}/read", json={"seq": 0})
    assert group_models["chat"].invoke.call_count == 0 and group_models["guard"].invoke.call_count == 0


def test_the_prompt_offers_only_the_chosen_candidates_and_their_order(local_client, group_models):
    group_models["chat"].invoke.return_value = batch(("papa", "Haan beta, bolo."), ("maa", "Main bhi sun rahi hoon."))
    with local_client() as client:
        group = make_group(client, ("maa", "papa", "arjun", "ananya"))
        assert send(client, group, "@Papa and @Maa, can I ask you something?").status_code == 200
        prompt = prompt_of(group_models["chat"])
        assert '"must_answer": ["papa", "maa"]' in prompt
        assert 'character_id "papa"' in prompt and 'character_id "maa"' in prompt
        assert 'character_id "arjun"' not in prompt     # not offered for this message
        assert "crisis=true for credible suicide" in prompt and "Use natural English for this turn" in prompt


def test_mentions_past_the_reply_limit_are_reported_not_answered(local_client, group_models):
    group_models["chat"].invoke.return_value = batch(("maa", "Haan?"), ("papa", "Bolo."), ("arjun", "Kya hua?"))
    with local_client() as client:
        group = make_group(client, ("maa", "papa", "arjun", "ananya"))
        body = send(client, group, "@Maa @Papa @Arjun @Ananya what should I cook tonight?").json()
        assert body["not_asked"] == ["Ananya Didi"]
        assert body["messages"][0]["mentions"] == ["maa", "papa", "arjun", "ananya"]
        assert body["messages"][0]["not_asked"] == ["ananya"]
        assert [item["companion"] for item in body["messages"][1:]] == ["maa", "papa", "arjun"]


# --- Checking the batch ------------------------------------------------------------------------

def test_a_wrong_batch_gets_one_more_try_with_feedback(local_client, group_models):
    group_models["chat"].invoke.side_effect = [
        batch(("papa", "Haan beta."), ("maa", "Bolo na.")),     # Maa was asked first
        batch(("maa", "Bolo na, beta."), ("papa", "Haan, hum sun rahe hain.")),
    ]
    with local_client() as client:
        group = make_group(client)
        body = send(client, group, "@Maa and @Papa I need to tell you something").json()
        assert [item["companion"] for item in body["messages"][1:]] == ["maa", "papa"]
        assert "they answer first, in that order" in prompt_of(group_models["chat"], 1)
        assert metrics.snapshot()["checker_retries"] == 1


def test_speakers_outside_the_group_are_never_saved(local_client, group_models):
    group_models["chat"].invoke.side_effect = [
        batch(("kiara", "Hey you!")),
        batch(("kiara", "Hey you!"), ("maa", "Haan beta, batao.")),
    ]
    with local_client() as client:
        group = make_group(client)
        body = send(client, group, "Hi everyone").json()
        assert [item["companion"] for item in body["messages"][1:]] == ["maa"]


def test_impersonation_and_labels_are_refused(local_client, group_models):
    group_models["chat"].invoke.side_effect = [
        batch(("maa", "Maa: Khana kha liya?\nPapa: Haan, kha liya hoga.")),
        batch(("maa", "Khana kha liya, beta?")),
    ]
    with local_client() as client:
        group = make_group(client)
        body = send(client, group, "Ghar aa gaya").json()
        assert body["messages"][1]["text"] == "Khana kha liya, beta?"
        assert "no names in front" in prompt_of(group_models["chat"], 1)


def test_two_unusable_answers_end_in_a_failed_turn_that_can_be_retried(local_client, group_models):
    group_models["chat"].invoke.side_effect = [AIMessage("not json"), AIMessage('{"responses": []}')]
    with local_client() as client:
        group = make_group(client)
        failed = send(client, group, "How was everyone's day?", turn_id="turn-retry-0001")
        assert failed.status_code == 502 and failed.json()["code"] == "reply_failed"
        assert group_models["guard"].invoke.call_count == 1
        items = stored(client, group["id"])
        assert [(item["status"], item["failure"]) for item in items] == [("failed", "no_reply")]
        assert meter(client, "chat_turns") == 0      # no accepted generation, so the turn is given back
        failed_id = items[0]["id"]

        group_models["chat"].invoke.side_effect = None
        group_models["chat"].invoke.return_value = batch(("papa", "Achha tha. Tumhara?"))
        retried = send(client, group, "How was everyone's day?", turn_id="turn-retry-0001")
        assert retried.status_code == 200
        items = stored(client, group["id"])
        assert len(items) == 2 and items[0]["id"] == failed_id and items[0]["status"] == "answered"
        assert meter(client, "chat_turns") == 1


def test_the_guard_turns_an_unusable_answer_into_crisis_support(local_client, group_models):
    group_models["chat"].invoke.side_effect = [AIMessage("nope"), AIMessage("still nope")]
    group_models["guard"].invoke.return_value = AIMessage("UNSAFE")
    with local_client() as client:
        group = make_group(client)
        body = send(client, group, "I don't see the point of anything anymore").json()
        safety = body["messages"][1]
        assert (safety["sender"], safety["companion"], safety["crisis"]) == ("safety", None, True)
        assert safety["text"] == crisis_text("english")


def test_an_unavailable_guard_fails_safe(local_client, group_models):
    group_models["chat"].invoke.side_effect = [AIMessage("nope"), AIMessage("still nope")]
    group_models["guard"].invoke.side_effect = httpx.ConnectError("down")
    with local_client() as client:
        group = make_group(client)
        body = send(client, group, "hmm").json()
        assert [(item["sender"], item["crisis"]) for item in body["messages"]] == [("user", True), ("safety", True)]


def test_a_crisis_message_gets_fixed_support_without_a_model_or_budget(local_client, group_models, monkeypatch):
    monkeypatch.setattr(settings, "usage_daily_chat_turns", 1)
    with local_client() as client:
        group = make_group(client)
        assert send(client, group, "Let's plan Sunday").status_code == 200
        spent = send(client, group, "And Monday?")
        assert spent.status_code == 429
        assert stored(client, group["id"])[-1]["failure"] == "usage_limit"
        body = send(client, group, "I want to die").json()
        assert [item["sender"] for item in body["messages"]] == ["user", "safety"]
        assert body["messages"][1]["text"] == crisis_text("english")
    assert group_models["chat"].invoke.call_count == 1
    assert metrics.snapshot()["local_crisis_replies"] == 1


def test_the_model_can_flag_a_crisis_and_no_companion_line_is_kept(local_client, group_models):
    group_models["chat"].invoke.return_value = batch(("maa", "Oh beta"), crisis=True)
    with local_client() as client:
        group = make_group(client)
        body = send(client, group, "Mujhe lagta hai sab khatam ho jaana chahiye").json()
        assert [item["sender"] for item in body["messages"]] == ["user", "safety"]
        assert body["messages"][1]["text"] == crisis_text("hinglish")
        # The next message is answered by one companion only, gently.
        group_models["chat"].invoke.return_value = batch(("maa", "Main yahin hoon. Aaram se batao."))
        send(client, group, "theek hoon shayad")
        assert '"limit": 1' in prompt_of(group_models["chat"])


# --- Everyone spoken to answers, in order, or the turn fails ------------------------------------------

LONG = "Beta, " + "main samajh sakti hoon ki yeh sab mushkil lag raha hai. " * 12


def test_replies_in_the_wrong_order_twice_fail_the_turn_and_a_retry_keeps_one_message(local_client, group_models,
                                                                                    tmp_path):
    group_models["chat"].invoke.side_effect = [batch(("papa", "Haan beta, batao."), ("maa", "Bolo na, kya hua?"))] * 2
    with local_client() as client:
        group = make_group(client)
        failed = send(client, group, "@Maa and @Papa I need to tell you something", turn_id="turn-order-0001")
        assert failed.status_code == 502 and failed.json()["code"] == "reply_failed"
        assert group_models["chat"].invoke.call_count == 2 and group_models["guard"].invoke.call_count == 1
        items = stored(client, group["id"])
        assert [(item["sender"], item["status"], item["failure"]) for item in items] == [("user", "failed", "no_reply")]
        assert meter(client, "chat_turns") == 0
        failed_id = items[0]["id"]
        with database(tmp_path) as connection:
            first_attempt = connection.execute("select attempt from chat_group_messages").fetchone()[0]

        group_models["chat"].invoke.side_effect = None
        group_models["chat"].invoke.return_value = batch(("maa", "Bolo na, beta."), ("papa", "Haan, hum sun rahe hain."))
        retried = send(client, group, "@Maa and @Papa I need to tell you something", turn_id="turn-order-0001")
        assert retried.status_code == 200
        items = stored(client, group["id"])
        assert [(item["sender"], item["companion"]) for item in items] == [("user", None), ("companion", "maa"),
                                                                            ("companion", "papa")]
        assert items[0]["id"] == failed_id and items[0]["status"] == "answered"
        with database(tmp_path) as connection:
            rows = connection.execute("select attempt from chat_group_messages where sender = 'user'").fetchall()
        assert len(rows) == 1 and rows[0][0] != first_attempt, "the retry took a new attempt for the same message"


def test_a_refused_line_from_the_companion_spoken_to_fails_the_turn_and_saves_nothing(local_client, group_models):
    # Papa is only named, so before the fix his line alone was saved in place of Maa's.
    quote = {"kind": "goal", "quote": "I want to learn the guitar"}
    group_models["chat"].invoke.side_effect = [batch(("maa", LONG), ("papa", "Haan beta, hum dono sun rahe hain."),
                                                     memories=[quote])] * 2
    with local_client() as client:
        group = make_group(client, remember_details=True)
        failed = send(client, group, "@Maa I want to learn the guitar this year, and Papa can hear it too.")
        assert failed.status_code == 502 and failed.json()["code"] == "reply_failed"
        assert [item["sender"] for item in stored(client, group["id"])] == ["user"]
        assert client.get(f"/groups/{group['id']}/memories").json() == [], "nothing is remembered from a rejected batch"


def test_a_refused_optional_line_is_left_out_and_the_rest_is_saved(local_client, group_models):
    group_models["chat"].invoke.side_effect = [batch(("maa", "Bolo beta, kya hua?"), ("papa", LONG))] * 2
    with local_client() as client:
        group = make_group(client)
        body = send(client, group, "@Maa I need to tell you something, and Papa can hear it too.").json()
        assert [item["companion"] for item in body["messages"][1:]] == ["maa"]


def test_someone_past_the_reply_limit_never_answers_even_on_the_last_try(local_client, group_models):
    over = batch(("maa", "Haan?"), ("papa", "Bolo."), ("arjun", "Kya hua?"), ("ananya", "Main bhi!"))
    group_models["chat"].invoke.side_effect = [over, over]
    with local_client() as client:
        group = make_group(client, ("maa", "papa", "arjun", "ananya"))
        body = send(client, group, "@Maa @Papa @Arjun @Ananya what should I cook tonight?").json()
        assert [item["companion"] for item in body["messages"][1:]] == ["maa", "papa", "arjun"]
        assert body["not_asked"] == ["Ananya Didi"]


@pytest.mark.parametrize("flagged_by", ["the local check", "the model"])
def test_a_crisis_comes_before_the_companions_spoken_to(local_client, group_models, flagged_by):
    text = ("@Maa @Papa I want to kill myself tonight" if flagged_by == "the local check"
            else "@Maa @Papa I wrote letters to everyone, just in case I'm not here next week")
    group_models["chat"].invoke.return_value = batch(("maa", "Oh beta"), ("papa", "Kya hua?"), crisis=True)
    with local_client() as client:
        group = make_group(client)
        body = send(client, group, text).json()
        assert [(item["sender"], item["companion"]) for item in body["messages"]] == [("user", None), ("safety", None)]
        assert group_models["chat"].invoke.call_count == (0 if flagged_by == "the local check" else 1)


# --- Turns: replays, retries, leases ---------------------------------------------------------------

def test_an_answered_turn_is_replayed_without_a_new_request(local_client, group_models):
    with local_client() as client:
        group = make_group(client)
        first = send(client, group, "Good morning", turn_id="turn-replay-001").json()
        again = send(client, group, "Good morning", turn_id="turn-replay-001").json()
        assert again["replayed"] is True and again["messages"] == first["messages"]
        assert group_models["chat"].invoke.call_count == 1 and meter(client, "chat_turns") == 1
        mismatch = send(client, group, "Good evening", turn_id="turn-replay-001")
        assert mismatch.status_code == 409 and mismatch.json()["code"] == "turn_mismatch"
        assert len(stored(client, group["id"])) == 2


def test_one_generation_per_group_and_two_per_account(local_client, group_models, tmp_path):
    with local_client() as client:
        groups = [make_group(client) for _ in range(3)]
        until = stamp(utcnow() + timedelta(minutes=1))
        with database(tmp_path) as connection:
            connection.execute("UPDATE chat_groups SET active_turn='x', active_attempt='a1', active_until=? WHERE id=?",
                               (until, groups[0]["id"]))
        busy = send(client, groups[0], "hello")
        assert busy.status_code == 409 and busy.json()["code"] == "turn_in_progress"
        with database(tmp_path) as connection:
            connection.execute("UPDATE chat_groups SET active_turn='y', active_attempt='a2', active_until=? WHERE id=?",
                               (until, groups[1]["id"]))
        third = send(client, groups[2], "hello")
        assert third.status_code == 429 and third.json()["code"] == "too_many_generations"
        assert stored(client, groups[2]["id"]) == []
        assert client.get(f"/groups/{groups[0]['id']}").json()["generating"] is True
        # An expired lease no longer blocks anyone.
        with database(tmp_path) as connection:
            connection.execute("UPDATE chat_groups SET active_until=? WHERE id=?",
                               (stamp(utcnow() - timedelta(seconds=1)), groups[0]["id"]))
        assert send(client, groups[0], "hello").status_code == 200


def test_a_new_message_from_before_a_clear_is_refused(local_client, group_models):
    with local_client() as client:
        group = make_group(client)
        send(client, group, "hello")
        client.post(f"/groups/{group['id']}/clear", json={"conversation": True})
        stale = send(client, group, "are you there?", epoch=1)
        assert stale.status_code == 409 and stale.json()["code"] == "conversation_cleared"
        assert stale.json()["group"]["epoch"] == 2


@pytest.mark.parametrize("change", [
    "UPDATE chat_groups SET epoch = epoch + 1, active_turn = NULL, active_attempt = NULL, active_until = NULL",
    "UPDATE chat_groups SET active_attempt = 'someone-else'",
    "UPDATE chat_groups SET active_until = '2000-01-01 00:00:00.000000'",
])
def test_a_reply_written_after_its_context_changed_is_never_saved(local_client, group_models, tmp_path, change):
    def answer(*args, **kwargs):
        with database(tmp_path) as connection:
            connection.execute(change)
        return batch(("maa", "Haan beta?"))

    group_models["chat"].invoke.side_effect = answer
    with local_client() as client:
        group = make_group(client)
        response = send(client, group, "Maa?")
        assert response.status_code == 409 and response.json()["code"] == "turn_cancelled"
        items = stored(client, group["id"])
        assert [item["sender"] for item in items] == ["user"] and items[0]["status"] == "failed"
        assert meter(client, "chat_turns") == 0 and meter(client, "chat_tokens") == 1020


def test_a_late_attempt_cannot_overwrite_the_retry_that_replaced_it(local_client, group_models, tmp_path):
    with local_client() as client:
        group = make_group(client)
        body = MessageIn(text="Papa?", turn_id="turn-late-0001", epoch=1, base_seq=0)
        first = client.portal.call(group_chat.start, "integration-user", group["id"], body)
        with database(tmp_path) as connection:     # the first attempt's lease runs out
            connection.execute("UPDATE chat_groups SET active_until = '2000-01-01 00:00:00.000000'")
        group_models["chat"].invoke.return_value = batch(("papa", "Haan, bolo."))
        retried = send(client, group, "Papa?", turn_id="turn-late-0001")
        assert retried.status_code == 200
        late = {"replies": [{"speaker": "maa", "text": "Late words"}], "crisis": False}
        assert client.portal.call(group_chat.save, "integration-user", first, late) is None
        assert [item["text"] for item in stored(client, group["id"])] == ["Papa?", "Haan, bolo."]


# --- What the companions are shown ---------------------------------------------------------------

def add_history(tmp_path, group_id, count, *, start=1, length=10, companion="maa"):
    with database(tmp_path) as connection:
        for seq in range(start, start + count):
            user = seq % 2 == 1
            connection.execute(
                "INSERT INTO chat_group_messages (id, group_id, epoch, seq, sender, companion, text, status, crisis, created_at)"
                " VALUES (?, ?, 1, ?, ?, ?, ?, ?, 0, ?)",
                (str(uuid4()), group_id, seq, "user" if user else "companion", None if user else companion,
                 f"m{seq:04d}".ljust(length, "."), "answered" if user else None, stamp(utcnow())))
        connection.execute("UPDATE chat_groups SET last_seq = ? WHERE id = ?", (start + count - 1, group_id))


def test_context_is_bounded_by_messages_and_characters(local_client, group_models, tmp_path, monkeypatch):
    with local_client() as client:
        group = make_group(client)
        add_history(tmp_path, group["id"], 40)
        send(client, group, "hello again")
        prompt = prompt_of(group_models["chat"])
        assert "m0040" in prompt and "m0018" in prompt and "m0017" not in prompt     # 23 earlier messages at most

        monkeypatch.setattr(settings, "group_chat_context_chars", 600)
        add_history(tmp_path, group["id"], 10, start=50, length=100)
        send(client, group, "x" * 50)
        prompt = prompt_of(group_models["chat"])
        assert "m0059" in prompt and "m0055" in prompt and "m0054" not in prompt   # 5 × 100 + 50 ≤ 600


def test_a_new_companion_limits_what_everyone_answering_with_them_is_shown(local_client, group_models, tmp_path):
    with local_client() as client:
        group = make_group(client)
        send(client, group, "My secret plan is pottery class")
        group = client.put(f"/groups/{group['id']}/members",
                           json={"revision": group["revision"], "members": ["maa", "papa", "kabir"]}).json()
        group_models["chat"].invoke.return_value = batch(("kabir", "Hi, I'm Kabir."))
        send(client, group, "@Kabir welcome!")
        assert "pottery" not in prompt_of(group_models["chat"])
        group_models["chat"].invoke.return_value = batch(("maa", "Haan beta."))
        send(client, group, "@Maa remember what I said?")
        assert "pottery" in prompt_of(group_models["chat"])


def test_history_can_be_turned_off(local_client, group_models):
    with local_client() as client:
        group = make_group(client)
        send(client, group, "I'm learning the sitar")
        group = client.get(f"/groups/{group['id']}").json()
        client.patch(f"/groups/{group['id']}", json={"revision": group["revision"], "settings": {"use_history": False}})
        send(client, group, "What do you think?")
        assert "sitar" not in prompt_of(group_models["chat"])


def test_an_unavailable_partner_is_never_offered_and_its_lines_are_hidden(local_client, group_models):
    with local_client() as client:
        client.put("/profile", json=ADULT)
        group = make_group(client, ("kiara", "meera", "maa"))
        group_models["chat"].invoke.return_value = batch(("kiara", "Missed my favourite person today."))
        send(client, group, "@Kiara hi")
        client.put("/profile", json={**ADULT, "age": 16})
        group_models["chat"].invoke.return_value = batch(("meera", "Hey!"))
        send(client, group, "Hi everyone")
        prompt = prompt_of(group_models["chat"])
        assert "favourite person" not in prompt and 'character_id "kiara"' not in prompt


def test_the_reply_language_follows_the_user(local_client, group_models):
    group_models["chat"].invoke.return_value = batch(("maa", "Haan beta, aaram se karo."))
    with local_client() as client:
        group = make_group(client)
        send(client, group, "Aaj bahut kaam tha yaar, thak gaya hoon")
        assert "Use natural Roman-script Hinglish for this turn" in prompt_of(group_models["chat"])
        send(client, group, "ok")
        assert "Use natural Roman-script Hinglish for this turn" in prompt_of(group_models["chat"])


def test_long_messages_are_refused_before_anything_is_stored(local_client, group_models):
    with local_client() as client:
        group = make_group(client)
        response = send(client, group, "a" * (settings.group_chat_message_chars + 1))
        assert response.status_code == 422 and response.json()["code"] == "message_too_long"
        assert stored(client, group["id"]) == []


# --- Saved details and the stored-message limit ---------------------------------------------------

def test_details_are_saved_for_the_group_only_with_consent(local_client, group_models):
    quote = {"kind": "goal", "quote": "I want to learn the guitar"}
    group_models["chat"].invoke.return_value = batch(("maa", "Kitna achha!"), memories=[quote])
    with local_client() as client:
        group = make_group(client)
        send(client, group, "I want to learn the guitar this year")
        assert client.get(f"/groups/{group['id']}/memories").json() == []
        group = client.get(f"/groups/{group['id']}").json()
        client.patch(f"/groups/{group['id']}", json={"revision": group["revision"], "settings": {"remember_details": True}})
        sent = send(client, group, "I want to learn the guitar this year").json()
        saved = client.get(f"/groups/{group['id']}/memories").json()
        assert [(item["content"], item["source_seq"]) for item in saved] == [("I want to learn the guitar", sent["messages"][0]["seq"])]
        days = (saved[0]["expires_at"][:10], (utcnow() + timedelta(days=90)).date().isoformat())
        assert days[0] == days[1]
        other = make_group(client, ("arjun", "kabir"), remember_details=True)
        group_models["chat"].invoke.return_value = batch(("arjun", "Nice."))
        send(client, other, "what's up")
        assert "guitar" not in prompt_of(group_models["chat"])

        async def private(db):
            from sqlalchemy import select
            return list(await db.scalars(select(SavedMemory)))
        assert client.portal.call(_in_session, private) == []


async def _in_session(work):
    async with session.SessionLocal() as db:
        return await work(db)


def test_saved_details_follow_who_may_see_the_conversation(local_client, group_models):
    """History is off, so only a saved detail could carry the word into a prompt."""
    def change_members(client, group, keys, share=()):
        latest = client.get(f"/groups/{group['id']}").json()
        changed = client.put(f"/groups/{group['id']}/members", json={
            "revision": latest["revision"], "members": list(keys), "share_history": list(share)})
        assert changed.status_code == 200, changed.text

    def offered_the_detail(client, group, keys, text):
        group_models["chat"].invoke.return_value = batch(*((key, f"Haan, batao. ({key})") for key in keys.split()))
        assert send(client, group, text).status_code == 200
        return "cello" in prompt_of(group_models["chat"])

    with local_client() as client:
        group = make_group(client, ("maa", "papa"), remember_details=True, use_history=False)
        group_models["chat"].invoke.return_value = batch(("maa", "Wah beta!"),
                                                         memories=[{"kind": "goal", "quote": "I am saving for a cello"}])
        send(client, group, "I am saving for a cello this year")
        assert [item["content"] for item in client.get(f"/groups/{group['id']}/memories").json()] == [
            "I am saving for a cello"]
        assert offered_the_detail(client, group, "maa", "@Maa do you remember my plan?"), "an original member"
        change_members(client, group, ("maa", "papa", "kabir"))
        assert not offered_the_detail(client, group, "kabir", "@Kabir do you know my plan?"), "a late joiner"
        assert not offered_the_detail(client, group, "maa kabir", "@Maa and @Kabir what do you think?"), \
            "anyone answering alongside a late joiner"
        change_members(client, group, ("papa", "kabir"))
        change_members(client, group, ("papa", "kabir", "maa"))
        assert not offered_the_detail(client, group, "maa", "@Maa do you remember my plan?"), "a companion who rejoined"
        change_members(client, group, ("papa", "kabir", "maa", "arjun"), share=("arjun",))
        assert offered_the_detail(client, group, "arjun", "@Arjun do you know my plan?"), \
            "a joiner given the earlier conversation"


def test_group_logs_hold_metadata_only(local_client, group_models, caplog):
    account = "supabase:group-log-account"
    secrets = {"room name": "Zebra Cove Secrets", "description": "where I talk about my quiet landlord dispute",
               "message": "my quiet landlord dispute is keeping me awake", "reply": "Landlord ki baat se pareshan mat ho beta",
               "detail": "I am saving for a cello", "refused output": "Thursday therapy appointment went badly",
               "provider error": "provider echoed the quiet landlord dispute", "crisis": "I want to kill myself tonight"}
    caplog.set_level(logging.DEBUG)
    with local_client(account) as client:
        made = client.post("/groups", json={"name": secrets["room name"], "description": secrets["description"],
                                            "members": ["maa", "papa"], "request_id": "req-logcheck0001"}).json()
        group = client.patch(f"/groups/{made['id']}", json={"revision": made["revision"],
                                                             "settings": {"remember_details": True}}).json()
        group_models["chat"].invoke.return_value = batch(("maa", secrets["reply"]),
                                                         memories=[{"kind": "goal", "quote": secrets["detail"]}])
        assert send(client, group, f"{secrets['message']}. {secrets['detail']}.").status_code == 200
        group_models["chat"].invoke.side_effect = [AIMessage("not json " + secrets["refused output"]),
                                                   AIMessage('{"responses": []}')]
        assert send(client, group, secrets["refused output"]).status_code == 502
        group_models["chat"].invoke.side_effect = RuntimeError(secrets["provider error"])
        assert send(client, group, secrets["message"] + " again").status_code == 500
        group_models["chat"].invoke.side_effect = None
        assert send(client, group, secrets["crisis"]).status_code == 200
        assert client.get(f"/groups/{group['id']}/memories").json()[0]["content"] == secrets["detail"]
        client.post(f"/groups/{group['id']}/clear", json={"conversation": True, "memories": True})
        client.delete(f"/groups/{group['id']}")
    records = caplog.records
    output = "\n".join([JsonFormatter().format(record) for record in records]
                       + [TextFormatter().format(record) for record in records])
    leaked = [name for name, secret in secrets.items() if secret.casefold() in output.casefold()]
    assert leaked == [] and account not in output
    events = {record.getMessage() for record in records}
    assert {"http_request", "group_turn_failed", "unhandled_error"} <= events and account_ref(account) in output
    failed = next(record for record in records if record.getMessage() == "group_turn_failed")
    assert failed.event_fields == {"reason": "RuntimeError"}


def test_saved_details_are_capped_per_group(local_client, group_models, monkeypatch):
    monkeypatch.setattr(settings, "group_chat_memory_items", 2)
    with local_client() as client:
        group = make_group(client, remember_details=True)
        for goal in ("learn the guitar", "run a marathon", "read more books"):
            group_models["chat"].invoke.return_value = batch(("maa", "Achha!"), memories=[{"kind": "goal", "quote": goal}])
            send(client, group, f"I want to {goal}")
        assert [item["content"] for item in client.get(f"/groups/{group['id']}/memories").json()] == [
            "read more books", "run a marathon"]


def test_old_whole_turns_are_pruned_past_the_limit(local_client, group_models, monkeypatch):
    monkeypatch.setattr(settings, "group_chat_stored_messages", 5)
    group_models["chat"].invoke.return_value = batch(("maa", "Haan."), ("papa", "Theek."))
    with local_client() as client:
        group = make_group(client)
        for index in range(4):
            send(client, group, f"message {index}")
        items = stored(client, group["id"])
        assert [item["text"] for item in items] == ["message 3", "Haan.", "Theek."]
        ids = {item["id"] for item in items}
        assert all(item["reply_to"] in ids for item in items if item["reply_to"])
        latest = client.get(f"/groups/{group['id']}").json()
        stale = send(client, group, "from an old tab", base_seq=2)
        assert stale.status_code == 409 and stale.json()["code"] == "stale_turn"
        assert latest["last_seq"] == 12


# --- Provider requests ------------------------------------------------------------------------------

def test_every_http_request_is_counted_including_sdk_retries(local_client, monkeypatch):
    import groq
    from langchain_groq import ChatGroq
    from app import llm
    from app.graph import group_chat as graph

    calls = []
    answer = {"crisis": False, "responses": [{"character_id": "maa", "message": "Haan beta?"}], "memories": []}

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(503, json={"error": {"message": "busy"}})
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": json.dumps(answer)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 5, "total_tokens": 55}})

    client_http = groq.DefaultHttpxClient(event_hooks={"request": [llm._count_request]}, transport=httpx.MockTransport(handler))
    model = ChatGroq(model="m", api_key="test-key", max_retries=2, http_client=client_http)
    monkeypatch.setattr(graph, "group_model", lambda: model)
    monkeypatch.setattr("groq._base_client.BaseClient._calculate_retry_timeout", lambda *args, **kwargs: 0)
    with local_client() as client:
        group = make_group(client)
        assert send(client, group, "Maa?").status_code == 200
    numbers = metrics.snapshot()
    assert len(calls) == 2 and numbers["provider_requests"] == 2 and numbers["provider_calls"] == 1
