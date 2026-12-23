"""Talking with a companion in Relax Together: Quiet Conversation, a shared gratitude reflection and words of
encouragement on request. Each is one turn of the temporary chat pipeline with fake models; nothing is
remembered, saved as a detail, written to a checkpoint or kept in the session."""
import logging
from uuid import uuid4

from app.db.models import RelaxSession, SavedMemory

TEEN = {"preferred_name": "Asha", "age": 16, "preferred_language": "english"}
ADULT = {"preferred_name": "Asha", "age": 30, "preferred_language": "english"}
PRIVATE = "my grandmother's garden smelled of jasmine"


def turn_id() -> str:
    return f"turn-{uuid4().hex[:12]}"


def begin(client, activity="quiet", companion="meera", **fields):
    body = {"request_id": f"req-{uuid4().hex[:12]}", "activity": activity, "companion": companion, "start": True, **fields}
    response = client.post("/relax/sessions", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def talk(client, session, message="I just want to sit for a bit.", expect=200, **fields):
    response = client.post(f"/relax/sessions/{session['id']}/talk", json={"message": message, "turn_id": turn_id(), **fields})
    assert response.status_code == expect, response.text
    return response.json()


def system_prompt(fake_models) -> str:
    return fake_models["chat"].invoke.call_args.args[0][0].content


def stored(client, model):
    async def read():
        from sqlalchemy import select
        from app.db import session
        async with session.SessionLocal() as db:
            return list(await db.scalars(select(model)))
    return client.portal.call(read)


def turns_used(client):
    async def read():
        from app.db import session
        from app.repositories import usage as repository
        from app.services import usage
        async with session.SessionLocal() as db:
            return (await repository.quantities(db, "integration-user", usage.usage_day())).get(("groq", "chat_turns"), 0)
    return client.portal.call(read)


def test_quiet_conversation_is_one_chat_turn_that_leaves_nothing_behind(local_client, fake_models):
    with local_client() as client:
        session = begin(client)
        history = [{"role": "user", "text": "Long day."}, {"role": "assistant", "text": "I'm here. Sit as long as you like."}]
        reply = talk(client, session, PRIVATE, history=history)
        assert reply["companion"] == "meera" and reply["reply"] and reply["crisis"] is False
        assert fake_models["chat"].invoke.call_count == 1
        prompt = system_prompt(fake_models)
        assert "Relax Together" in prompt and "a quiet pause is fine" in prompt
        assert "Long day." in prompt, "the device's earlier turns are the only context"
        assert "No consent to save details" in prompt
        assert turns_used(client) == 1
        [row] = stored(client, RelaxSession)
        assert PRIVATE not in str(row.config) + str(row.state), "the conversation is never kept with the session"
        assert stored(client, SavedMemory) == []
        later = client.get(f"/relax/sessions/{session['id']}").json()
        assert later["version"] == session["version"], "talking doesn't change the session"
        assert client.app.state.graph.checkpointer is not None
        saved = client.portal.call(client.app.state.graph.checkpointer.aget, {"configurable": {"thread_id": f"integration-user:relax:{session['id']}"}})
        assert saved is None, "no checkpoint is written"


def test_a_crisis_message_gets_the_fixed_safety_reply_without_a_model_or_budget(local_client, fake_models):
    with local_client() as client:
        session = begin(client)
        reply = talk(client, session, "I want to kill myself")
        assert reply["crisis"] is True and reply["reply"]
        fake_models["chat"].invoke.assert_not_called()
        assert turns_used(client) == 0


def test_talking_needs_an_open_conversation_with_an_eligible_companion(local_client, fake_models):
    with local_client() as client:
        client.put("/profile", json=ADULT)
        focus = begin(client, "focus")
        assert talk(client, focus, expect=409)["code"] == "no_conversation"
        client.post(f"/relax/sessions/{focus['id']}/actions", json={"type": "end", "version": focus["version"]})
        alone = begin(client, companion=None)
        assert talk(client, alone, expect=409)["code"] == "no_companion"
        client.post(f"/relax/sessions/{alone['id']}/actions", json={"type": "end", "version": alone["version"]})
        assert talk(client, alone, expect=409)["code"] == "session_finished"
        partner = begin(client, companion="kiara")
        client.put("/profile", json=TEEN)
        assert talk(client, partner, expect=403)["code"] == "forbidden", "eligibility is checked again before every call"
    with local_client("someone-else") as other:
        assert other.post(f"/relax/sessions/{partner['id']}/talk", json={"message": "hi", "turn_id": turn_id()}).status_code == 404
    fake_models["chat"].invoke.assert_not_called()


def test_a_shared_gratitude_reflection_is_sent_only_by_the_talk_request_and_never_logged(local_client, fake_models, caplog):
    caplog.set_level(logging.DEBUG)
    with local_client() as client:
        session = begin(client, "gratitude", companion="maa")
        assert fake_models["chat"].invoke.call_count == 0, "starting a reflection asks nothing"
        talk(client, session, PRIVATE)
        assert "chose to share it with you" in system_prompt(fake_models)
        [row] = stored(client, RelaxSession)
        assert PRIVATE not in str(row.config) + str(row.state)
    assert all(PRIVATE not in record.getMessage() for record in caplog.records)


def test_words_of_encouragement_are_asked_for_explicitly_and_respect_the_off_switch(local_client, fake_models):
    with local_client() as client:
        session = begin(client, "focus", companion="arjun", language="hinglish")
        response = client.post(f"/relax/sessions/{session['id']}/words", json={"turn_id": turn_id()})
        assert response.status_code == 200 and response.json()["companion"] == "arjun"
        assert fake_models["chat"].invoke.call_count == 1
        prompt = system_prompt(fake_models)
        assert "asked for a few words of encouragement" in prompt and "a focus session" in prompt
        assert "Don't ask them to keep going" in prompt
        client.post(f"/relax/sessions/{session['id']}/actions", json={"type": "end", "version": session["version"]})
        quiet = begin(client, "focus", companion="arjun", config={"encouragement": False})
        off = client.post(f"/relax/sessions/{quiet['id']}/words", json={"turn_id": turn_id()})
        assert off.status_code == 409 and off.json()["code"] == "encouragement_off"
        assert client.post(f"/relax/sessions/{quiet['id']}/words", json={"turn_id": turn_id(), "message": "x"}).status_code == 422
    assert fake_models["chat"].invoke.call_count == 1


def test_sessions_that_nobody_talks_in_make_no_model_calls(local_client, fake_models):
    with local_client() as client:
        for activity, config in (("breathing", {}), ("focus", {}), ("study", {}), ("ambient", {}),
                                 ("relaxation", {"script": "body-check-in"}), ("story", {"story": "paper-boat"})):
            session = begin(client, activity, config=config)
            client.post(f"/relax/sessions/{session['id']}/encourage", json={"version": session["version"]})
            client.get("/relax/stats")
            client.post(f"/relax/sessions/{session['id']}/actions", json={"type": "end", "version": session["version"] + 1})
        assert turns_used(client) == 0
    fake_models["chat"].invoke.assert_not_called()
    fake_models["guard"].invoke.assert_not_called()
