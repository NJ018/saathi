"""Server conversation context and its generations (docs/SETTINGS_PRIVACY.md#conversation-generations):
deleting it per conversation, companion or account, the conflicts old tabs and retries get, starting again,
the fenced checkpoint saver, adoption of older threads and the export. Every account and message is synthetic."""
import asyncio
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from sqlalchemy import select

from app.api import auth, chat
from app.db import fence, session
from app.db.models import AccountDeletion, AuthSession, ConversationThread, SavedMemory, utcnow
from app.graph import checkpoint_store as store
from app.graph.fenced_saver import FencedSqliteSaver
from app.services import conversations
from tests.conftest import turn_message
from tests.deletion_helpers import enable_deletion, grant


def run(client, function, *args, **kwargs):
    async def call():
        return await function(*args, **kwargs)
    return client.portal.call(call)


def turn(client, conversation="c1", persona="friend", message="Hello there", turn_id=None, generation=None,
         expect=200, **extra):
    body = {"persona": persona, "message": message, "conversation_id": conversation,
            "turn_id": turn_id or f"t-{uuid4().hex[:12]}", **extra}
    if generation is not None:
        body["context_generation"] = generation
    response = client.post("/chat", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def confirm(client, purpose="conversations", at=None):
    """A recent email-code confirmation on the signed-in session, as /auth/recent/verify records one."""
    token_hash = sha256(client.cookies[auth.cookie_name()].encode()).hexdigest()

    async def write():
        async with session.SessionLocal() as db:
            user_id = await db.scalar(select(AuthSession.user_id).where(AuthSession.token_hash == token_hash))
            await grant(db, token_hash, user_id, purpose)
            if at is not None:
                with fence.lifted():
                    await db.execute(AuthSession.__table__.update().where(AuthSession.token_hash == token_hash)
                                     .values(recent_auth_at=at))
                    await db.commit()
    client.portal.call(write)


def delete(client, *, confirmed=True, **body):
    if confirmed:
        confirm(client)
    return client.post("/chat/conversations/delete", json=body)


def threads(client, thread_id):
    return run(client, store.count_threads, client.app.state.saver, [thread_id])


def prefix(client, value):
    return run(client, store.count_prefix, client.app.state.saver, value)


def registry(client, user_id="integration-user"):
    async def read():
        async with session.SessionLocal() as db:
            return {row.thread_key: (row.generation, row.deleted_generation, row.purged_generation)
                    for row in await db.scalars(select(ConversationThread).where(ConversationThread.user_id == user_id))}
    return client.portal.call(read)


def test_a_new_conversation_starts_at_generation_one_under_its_existing_thread_id(local_client, fake_models):
    with local_client() as client:
        first = turn(client)
        assert first["context_generation"] == 1
        assert threads(client, "integration-user:friend:c1") > 0, "generation 1 keeps the ID conversations always had"
        assert registry(client) == {"integration-user:friend:c1": (1, 0, 0)}
        assert turn(client, generation=1)["context_generation"] == 1


def test_deleting_one_conversation_refuses_its_next_turn_and_removes_every_checkpoint(local_client, fake_models,
                                                                                  sign_in_test_account):
    with local_client() as client:
        turn(client, "c1")
        turn(client, "c1", message="Second message")
        turn(client, "c2")
        mine = client.cookies.get("__Host-saathi_session")
        client.cookies.clear()
        sign_in_test_account(client, "integration-user2")           # an ID that starts the same way
        turn(client, "c1")
        client.cookies.clear()
        client.cookies.set("__Host-saathi_session", mine)

        deleted = delete(client, scope="conversation", persona="friend", conversation_id="c1")
        assert deleted.status_code == 200 and deleted.json() == {"deleted": 1, "pending": 0}
        assert threads(client, "integration-user:friend:c1") == 0
        assert threads(client, "integration-user:friend:c2") > 0
        assert prefix(client, "integration-user2:") > 0
        refused = turn(client, "c1", expect=409)
        assert refused["code"] == "conversation_deleted" and refused["context_generation"] == 1
        assert threads(client, "integration-user:friend:c1") == 0, "the refused turn wrote nothing"
        assert delete(client, scope="conversation", persona="friend", conversation_id="c1").json()["deleted"] == 0


def test_every_namespace_and_pending_write_of_a_conversation_is_removed(local_client, fake_models):
    with local_client() as client:
        turn(client, "c1")
        saver = client.app.state.saver

        async def add_rows():
            async with saver.lock:
                for thread_id in ("integration-user:friend:c1", "integration-user2:friend:c1"):
                    for namespace in ("", "child:1", "child:2|grandchild:3"):
                        await saver.conn.execute(
                            "INSERT OR IGNORE INTO checkpoints (thread_id, checkpoint_ns, checkpoint_id, type, checkpoint, "
                            "metadata) VALUES (?, ?, ?, 'msgpack', x'00', x'00')", (thread_id, namespace, "extra"))
                        await saver.conn.execute(
                            "INSERT INTO writes (thread_id, checkpoint_ns, checkpoint_id, task_id, idx, channel, type, "
                            "value) VALUES (?, ?, 'pending', 'task', 0, 'messages', 'msgpack', x'00')", (thread_id, namespace))
                await saver.conn.commit()
        client.portal.call(add_rows)
        assert delete(client, scope="conversation", persona="friend", conversation_id="c1").status_code == 200
        assert threads(client, "integration-user:friend:c1") == 0
        assert threads(client, "integration-user2:friend:c1") == 6, "the near-prefix account's rows stay"


def test_a_retried_turn_of_a_deleted_conversation_is_refused_not_replayed(local_client, fake_models):
    with local_client() as client:
        answered = turn(client, "c1", turn_id="answered-1")
        assert turn(client, "c1", turn_id="answered-1")["replayed"] is True, "a retry replays while it's live"
        calls = fake_models["chat"].invoke.call_count
        delete(client, scope="conversation", persona="friend", conversation_id="c1")
        refused = turn(client, "c1", turn_id="answered-1", expect=409)
        assert refused["code"] == "conversation_deleted" and answered["reply"] not in str(refused)
        assert fake_models["chat"].invoke.call_count == calls


def test_a_replay_read_just_before_a_deletion_commits_is_still_refused(local_client, fake_models, monkeypatch):
    with local_client() as client:
        turn(client, "c1", turn_id="answered-2")
        original = chat.turns.find_answer

        def found_then_deleted(stored, turn_id):
            answer = original(stored, turn_id)
            client_loop_delete.append(True)
            return answer
        client_loop_delete = []
        monkeypatch.setattr(chat.turns, "find_answer", found_then_deleted)
        original_live = conversations.still_live

        async def deleted_meanwhile(db, conversation):
            if client_loop_delete:
                with fence.account(conversation.user_id):
                    await conversations.delete(client.app.state.saver, conversation.user_id,
                                               history_key=conversation.history_key,
                                               conversation_id=conversation.conversation_id)
                client_loop_delete.clear()
            return await original_live(db, conversation)
        monkeypatch.setattr(conversations, "still_live", deleted_meanwhile)
        refused = turn(client, "c1", turn_id="answered-2", expect=409)
        assert refused["code"] == "conversation_deleted"


def test_starting_again_opens_an_empty_generation_and_old_tabs_get_a_conflict(local_client, fake_models):
    with local_client() as client:
        turn(client, "c1", message="Something only the old generation heard")
        delete(client, scope="conversation", persona="friend", conversation_id="c1")
        restarted = client.post("/chat/conversations/restart", json={"persona": "friend", "conversation_id": "c1"})
        assert restarted.status_code == 200 and restarted.json() == {"context_generation": 2}
        fake_models["chat"].invoke.reset_mock()
        # An old tab still thinks it is in generation 1 and sends its saved messages as history.
        old_tab = turn(client, "c1", expect=409, history=[{"role": "user", "text": "Something only the old "
                                                                                  "generation heard"}])
        assert old_tab["code"] == "conversation_outdated" and old_tab["context_generation"] == 2
        assert not fake_models["chat"].invoke.called
        fresh = turn(client, "c1", generation=2, message="Starting over")
        assert fresh["context_generation"] == 2
        prompt = fake_models["chat"].invoke.call_args.args[0]
        assert not any("only the old generation" in str(message.content) for message in prompt)
        assert threads(client, "integration-user:~2:friend:c1") > 0 and threads(client, "integration-user:friend:c1") == 0
        assert turn(client, "c1", generation=3, expect=409)["code"] == "conversation_outdated", \
            "a client can't invent a generation either"
        assert registry(client)["integration-user:friend:c1"] == (2, 1, 1)


def test_only_a_deleted_conversation_can_start_again(local_client, fake_models):
    with local_client() as client:
        turn(client, "c1")
        live = client.post("/chat/conversations/restart", json={"persona": "friend", "conversation_id": "c1"})
        assert live.status_code == 409 and live.json()["code"] == "conversation_active"
        missing = client.post("/chat/conversations/restart", json={"persona": "friend", "conversation_id": "never"})
        assert missing.status_code == 404
        delete(client, scope="conversation", persona="friend", conversation_id="c1")
        assert client.post("/chat/conversations/restart", json={"persona": "friend", "conversation_id": "c1"}).json() == \
            {"context_generation": 2}
        again = client.post("/chat/conversations/restart", json={"persona": "friend", "conversation_id": "c1"})
        assert again.status_code == 409, "starting again twice doesn't skip a generation"


def test_a_deletion_during_a_turn_refuses_its_checkpoint_writes(local_client, fake_models, monkeypatch):
    with local_client() as client:
        turn(client, "c1")
        written = threads(client, "integration-user:friend:c1")
        original = chat.invoke_graph

        async def deleted_while_thinking(graph, messages, character, voice_requested, thread, context):
            await conversations.delete(client.app.state.saver, "integration-user", history_key="friend",
                                       conversation_id="c1")
            return await original(graph, messages, character, voice_requested, thread, context)
        monkeypatch.setattr(chat, "invoke_graph", deleted_while_thinking)
        refused = turn(client, "c1", expect=409)
        assert refused["code"] == "conversation_deleted"
        assert written and threads(client, "integration-user:friend:c1") == 0


def test_a_deletion_after_the_reply_saves_none_of_its_details(local_client, fake_models, monkeypatch):
    with local_client() as client:
        fake_models["chat"].invoke.return_value = turn_message(
            "Noted.", memories=[{"kind": "goal", "quote": "I want to learn guitar"}])
        assert turn(client, "c0", persona="meera", message="I want to learn guitar", save_details=True)
        assert client.get("/memories", params={"persona": "meera"}).json(), "saved while the conversation is live"
        assert client.post("/memories/forget-all", json={"confirm": "forget-all"}).status_code == 200
        original = chat.invoke_graph

        async def deleted_after_reply(*args):
            state = await original(*args)
            await conversations.delete(client.app.state.saver, "integration-user", history_key="meera",
                                       conversation_id="c1")
            return state
        monkeypatch.setattr(chat, "invoke_graph", deleted_after_reply)
        answered = turn(client, "c1", persona="meera", message="I want to learn guitar", save_details=True)
        assert answered["reply"]

        async def saved():
            async with session.SessionLocal() as db:
                return (await db.scalars(select(SavedMemory.id))).all()
        assert client.portal.call(saved) == []
        assert threads(client, "integration-user:meera:c1") == 0


def test_deleting_a_companion_or_everything_and_what_each_needs(local_client, fake_models):
    with local_client() as client:
        for conversation, persona in (("c1", "friend"), ("c2", "friend"), ("c3", "papa")):
            turn(client, conversation, persona=persona)
        summary = client.get("/chat/conversations").json()
        assert summary["total"] == 3 and summary["companions"]["aarav"] == 2, "by companion, as the browser names them"
        assert delete(client, scope="companion", persona="friend").json() == {"deleted": 2, "pending": 0}
        assert client.get("/chat/conversations").json()["total"] == 1
        assert turn(client, "c3", persona="papa")["context_generation"] == 1, "another companion carries on"
        for body in ({"scope": "all"}, {"scope": "all", "confirm": "yes"}, {"scope": "companion"},
                     {"scope": "conversation", "persona": "friend"}, {"scope": "everything"}):
            assert delete(client, **body).status_code == 422, body
        assert delete(client, scope="companion", persona="nobody").status_code == 404
        assert delete(client, scope="all", confirm="delete-all").json() == {"deleted": 1, "pending": 0}
        assert prefix(client, "integration-user:") == 0
        assert turn(client, "c4")["context_generation"] == 1, "a new conversation is a new conversation"


def test_deleting_server_context_needs_a_recent_confirmation_on_this_session(local_client, fake_models,
                                                                           sign_in_test_account):
    with local_client() as client:
        turn(client, "c1")
        turn(client, "c2", persona="papa")
        body = {"scope": "companion", "persona": "friend"}
        refused = delete(client, confirmed=False, **body)
        assert refused.status_code == 403, refused.text
        assert refused.json()["code"] == "recent_auth_required" and refused.json()["purpose"] == "conversations"
        confirm(client, purpose="export")
        assert delete(client, confirmed=False, **body).status_code == 403, "a confirmation for something else"
        confirm(client, at=utcnow() - timedelta(minutes=11))
        assert delete(client, confirmed=False, **body).status_code == 403, "a confirmation that ran out"
        mine = client.cookies.get(auth.cookie_name())
        client.cookies.clear()
        sign_in_test_account(client, "integration-user")
        confirm(client)
        client.cookies.clear()
        client.cookies.set(auth.cookie_name(), mine)
        assert delete(client, confirmed=False, **body).status_code == 403, "another session's confirmation"
        assert client.get("/chat/conversations").json()["total"] == 2, "nothing was deleted"

        confirm(client)
        assert delete(client, confirmed=False, **body).json() == {"deleted": 1, "pending": 0}
        assert delete(client, confirmed=False, scope="all", confirm="delete-all").json() == {"deleted": 1, "pending": 0}, \
            "reusable on this session for its ten minutes"


def test_temporary_chats_keep_no_server_context(local_client, fake_models):
    with local_client() as client:
        answered = turn(client, "temp", remember=False)
        assert answered["context_generation"] is None
        assert registry(client) == {} and prefix(client, "integration-user:") == 0


def test_a_deleted_voice_conversation_is_refused_before_transcribing(local_client, fake_models, monkeypatch):
    from app.api import chat as chat_api
    heard = []

    async def transcribe(name, data):
        heard.append(name)
        return "Hello by voice"
    monkeypatch.setattr(chat_api, "transcribe", transcribe)
    with local_client() as client:
        turn(client, "v1")
        delete(client, scope="conversation", persona="friend", conversation_id="v1")
        response = client.post("/chat/voice", data={"persona": "friend", "conversation_id": "v1", "turn_id": "voice-turn-1"},
                               files={"audio": ("note.webm", b"synthetic-audio", "audio/webm")})
        assert response.status_code == 409 and response.json()["code"] == "conversation_deleted"
        assert heard == []


# --- The saver -----------------------------------------------------------------------------------------------

def test_the_saver_refuses_every_write_outside_a_fenced_live_conversation(local_client, fake_models):
    from langgraph.checkpoint.base import empty_checkpoint
    with local_client() as client:
        turn(client, "c1")
        saver = client.app.state.saver
        live = conversations.Conversation("integration-user", "friend", "c1", 1)
        checkpoint = empty_checkpoint()

        async def attempt(configurable, state):
            token = fence._state.set(state)
            try:
                await saver.aput({"configurable": {"checkpoint_ns": "", **configurable}}, checkpoint, {}, {})
            finally:
                fence._state.reset(token)
        mine = fence.Scope("integration-user")
        refusals = [
            ({"thread_id": live.checkpoint_id}, mine),                                     # no generation named
            ({**live.configurable()}, fence.STRICT),                                       # outside any account
            ({**live.configurable()}, fence.LIFTED),                                       # not even an operator
            ({**live.configurable()}, fence.Scope("integration-user2")),                   # another account
            ({**live.configurable(), "thread_id": "integration-user:friend:other"}, mine),  # ID that doesn't match
            ({**live.configurable(), conversations.GENERATION_KEY: True}, mine),
        ]
        for configurable, state in refusals:
            with pytest.raises(conversations.UnfencedCheckpoint):
                client.portal.call(attempt, configurable, state)
        with pytest.raises(conversations.ConversationDeleted):
            client.portal.call(attempt, conversations.Conversation("integration-user", "friend", "c1", 2).configurable(),
                               mine)
        client.portal.call(attempt, live.configurable(), mine)          # the live generation, fenced: written
        for method in (saver.put, saver.put_writes, saver.copy_thread):
            with pytest.raises(conversations.UnfencedCheckpoint):
                method({"configurable": live.configurable()}, checkpoint, {}, {})
        with pytest.raises(conversations.UnfencedCheckpoint):
            client.portal.call(saver.acopy_thread, live.checkpoint_id, "integration-user:friend:copy")


def test_ids_from_clients_cant_reach_another_generation_or_account():
    assert conversations.parse_for("acct", "acct:friend:x") == conversations.Conversation("acct", "friend", "x", 1)
    assert conversations.parse_for("acct", "acct:~2:friend:x").generation == 2
    for thread_id in ("acct:~1:friend:x", "acct:~02:friend:x", "acct:~two:friend:x", "acct:unknown:x",
                      "acct2:friend:x", "acc:friend:x"):
        assert conversations.parse_for("acct", thread_id) is None, thread_id
    assert conversations.parse_any("supabase:4b0c2a7e-5f7d-4f6e-9a3e-2d1c0b9a8f70:~3:papa:abc") == \
        conversations.Conversation("supabase:4b0c2a7e-5f7d-4f6e-9a3e-2d1c0b9a8f70", "papa", "abc", 3)
    # A conversation ID chosen by a client stays inside its own conversation: "~" only follows the account.
    assert conversations.from_key("acct", "acct:friend:~2:friend:x", 1).checkpoint_id == "acct:friend:~2:friend:x"


# --- Adoption and the export ---------------------------------------------------------------------------------

def test_startup_adopts_older_threads_and_skips_accounts_being_deleted(local_client, fake_models, tmp_path, monkeypatch):
    # Deletion records exist only where a ledger is bound (app.services.ledger_guard).
    enable_deletion(monkeypatch, tmp_path)
    from langchain_core.messages import HumanMessage

    from app.graph.builder import build_graph
    from app.graph.context import TurnContext
    from app.personas.registry import get_character

    async def old_backend():
        # Conversations as a backend from before 0010 kept them: real turns, no registry, no fence.
        async with AsyncSqliteSaver.from_conn_string(str(tmp_path / "checkpoints.db")) as saver:
            await saver.setup()
            graph = build_graph(checkpointer=saver)
            for thread_id, persona in (("integration-user:friend:old", "friend"), ("integration-user:~3:papa:later", "papa"),
                                       ("being-deleted:friend:x", "friend"), ("not-a-thread", "friend")):
                await chat.invoke_graph(graph, [HumanMessage("Earlier words")], get_character(persona), False,
                                        thread_id, TurnContext())
    asyncio.run(old_backend())

    with local_client() as client:
        async def as_before_0010():
            # The marker, and a registry that doesn't know the old threads yet.
            with fence.lifted():
                async with session.SessionLocal() as db:
                    now = utcnow()
                    db.add(AccountDeletion(user_id="being-deleted", deletion_id=str(uuid4()), status_token_hash="e" * 64,
                                           requested_at=now, next_run_at=now, updated_at=now,
                                           provider_status="not_applicable"))
                    await db.execute(ConversationThread.__table__.delete())
                    await db.commit()
        client.portal.call(as_before_0010)
    with local_client() as client:
        assert registry(client) == {"integration-user:friend:old": (1, 0, 0), "integration-user:papa:later": (3, 0, 0)}
        assert registry(client, "being-deleted") == {}
        assert turn(client, "old")["context_generation"] == 1, "an adopted conversation carries on"
        assert turn(client, "later", persona="papa", generation=3)["context_generation"] == 3
        assert prefix(client, "not-a-thread") > 0 and prefix(client, "being-deleted:") > 0, "adoption deletes nothing"


def test_the_export_shows_only_each_conversations_live_generation(local_client, fake_models):
    from tests.test_account_export import grant
    with local_client() as client:
        turn(client, "c1", message="Old words")
        turn(client, "c2", message="Kept words")
        delete(client, scope="conversation", persona="friend", conversation_id="c1")
        client.post("/chat/conversations/restart", json={"persona": "friend", "conversation_id": "c1"})
        turn(client, "c1", generation=2, message="New words")
        grant(client)
        items = client.get("/account/export/conversations").json()["items"]
        texts = {item["conversation_id"]: [message["text"] for message in item["messages"]] for item in items}
        assert set(texts) == {"c1", "c2"}
        assert "New words" in texts["c1"] and "Old words" not in str(texts)


def test_a_deleted_generation_waiting_to_be_purged_is_left_out_of_the_export(local_client, fake_models, monkeypatch):
    from tests.test_account_export import grant
    with local_client() as client:
        turn(client, "c1", message="Waiting to be purged")

        async def fail(saver, row):
            return False                    # as if the checkpoint store were unavailable
        monkeypatch.setattr(conversations, "purge", fail)
        assert delete(client, scope="conversation", persona="friend", conversation_id="c1").json() == \
            {"deleted": 1, "pending": 1}
        assert threads(client, "integration-user:friend:c1") > 0
        grant(client)
        assert client.get("/account/export/conversations").json()["items"] == []
