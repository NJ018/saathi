"""The account's server export (S16): confirmation, account scoping, allowlists and pages."""
import json
from datetime import date, timedelta

import pytest
from sqlalchemy import text

from app.db import session
from app.db.models import (ChatGroup, ChatGroupMessage, DiaryEntry, MoodCheckin, SavedMemory, UsageEvent, User, utcnow)
from app.services import account_export

MINE, THEIRS = "integration-user", "other-user"
SECRET = "theirs-only-text"


def grant(client, user_id=MINE, purpose="export", minutes_ago=0):
    at = (utcnow() - timedelta(minutes=minutes_ago)).replace(tzinfo=None).isoformat(sep=" ")

    async def write():
        async with session.engine.begin() as connection:
            await connection.execute(text("UPDATE auth_sessions SET recent_auth_at = :at, recent_auth_purpose = :purpose "
                                          "WHERE user_id = :user"), {"at": at, "purpose": purpose, "user": user_id})
    client.portal.call(write)


def seed(client, user_id, marker, entries=1):
    now = utcnow()

    async def write():
        async with session.SessionLocal() as db:
            db.add(User(id=user_id, name=f"{marker} name", is_adult=True, age=30, preferred_language="english"))
            for number in range(entries):
                db.add(DiaryEntry(id=f"{user_id}-entry-{number}", user_id=user_id, client_id=f"{marker}-{number}",
                                  title=f"{marker} title {number}", body=f"{marker} body", journal_date=date(2026, 12, 1),
                                  mood="calm", tags=[], content_bytes=10, version=1, created_at=now, updated_at=now))
            db.add(MoodCheckin(id=f"{user_id}-mood", user_id=user_id, client_id=f"{marker}-mood", mood="calm", intensity=2,
                               note=f"{marker} note", recorded_at=now, local_date=date(2026, 12, 1), time_zone="UTC",
                               source="mood-insights", version=1, created_at=now, updated_at=now))
            db.add(SavedMemory(id=f"{user_id}-detail", user_id=user_id, persona="friend", kind="goal",
                               content=f"{marker} detail", expires_at=now + timedelta(days=30)))
            db.add(ChatGroup(id=f"{user_id[:20]}-group", user_id=user_id, template=None, status="active",
                             name=f"{marker} group", description="", icon="leaf", tone="warm", settings={}))
            db.add(ChatGroupMessage(id=f"{user_id[:20]}-message", group_id=f"{user_id[:20]}-group", epoch=1, seq=1,
                                    sender="user", text=f"{marker} group message", crisis=True))
            db.add(UsageEvent(user_id=user_id, persona="friend", message_chars=12, crisis=True))
            await db.commit()
    client.portal.call(write)


def everything(client):
    """Walk every category and page like the browser does."""
    pages = {}
    for category in account_export.CATEGORIES:
        cursor, items, seen = None, [], 0
        while True:
            page = client.get(f"/account/export/{category}", params={"cursor": cursor} if cursor else None)
            assert page.status_code == 200, (category, page.text)
            assert page.headers["cache-control"] == "no-store"
            body = page.json()
            items += body["items"]
            cursor = body["next_cursor"]
            seen += 1
            if cursor is None:
                break
            assert seen < 100
        pages[category] = items
    return pages


def test_the_export_needs_a_recent_confirmation_for_export_on_this_session(local_client, sign_in_test_account):
    with local_client() as client:
        assert client.get("/account/export").json()["code"] == "recent_auth_required"
        assert client.get("/account/export/diary").status_code == 403
        grant(client, purpose="sessions")
        assert client.get("/account/export").status_code == 403, "a confirmation for another purpose doesn't count"
        grant(client, minutes_ago=11)
        assert client.get("/account/export").status_code == 403, "older than ten minutes"
        grant(client)
        described = client.get("/account/export").json()
        assert described["format"] == "saathi-server-export" and described["version"] == 1
        assert [item["name"] for item in described["categories"]] == list(account_export.CATEGORIES)
        assert "not your complete chat history" in described["categories"][4]["description"]
        assert described["excluded"] and described["limitations"]
        # The file says plainly that it isn't one snapshot and that a failed category is incomplete.
        assert any("not as one snapshot" in line for line in described["limitations"])
        assert any("partial failures" in line for line in described["limitations"])
        assert client.get("/account/export/unknown").status_code == 422
        assert client.get("/account/export/usage", params={"cursor": "not-a-number"}).status_code == 422
        assert client.get("/account/export/diary", params={"cursor": "bad cursor!"}).status_code == 422

        # Another session of the same account has no confirmation.
        client.cookies.clear()
        sign_in_test_account(client, MINE)
        assert client.get("/account/export").status_code == 403


def test_an_export_holds_only_this_accounts_data_and_none_of_the_excluded_fields(local_client, fake_models, sign_in_test_account):
    with local_client() as client:
        seed(client, MINE, "mine")
        seed(client, THEIRS, SECRET)
        assert client.post("/chat", json={"persona": "friend", "message": "My exam is tomorrow"}).status_code == 200
        assert client.post("/chat", json={"persona": "maa", "message": "Long day", "conversation_id": "second-chat"}).status_code == 200
        client.cookies.clear()
        sign_in_test_account(client, THEIRS)
        assert client.post("/chat", json={"persona": "friend", "message": SECRET}).status_code == 200
        client.cookies.clear()
        sign_in_test_account(client, MINE)
        grant(client)

        pages = everything(client)
        dumped = json.dumps(pages)
        assert SECRET not in dumped, "nothing of another account's"
        assert pages["account"][0]["profile"]["preferred_name"] == "mine name"
        assert [item["title"] for item in pages["diary"]] == ["mine title 0"]
        assert [item["note"] for item in pages["moods"]] == ["mine note"]
        assert [item["quote"] for item in pages["saved_details"]] == ["mine detail"]
        assert [message["text"] for message in pages["groups"][0]["messages"]] == ["mine group message"]
        assert {item["type"] for item in pages["usage"]} >= {"message"}

        conversations = {item["history_key"]: item for item in pages["conversations"]}
        assert set(conversations) == {"friend", "parent"}
        assert conversations["parent"]["conversation_id"] == "second-chat"
        assert [message["from"] for message in conversations["friend"]["messages"]] == ["you", "companion"]
        assert conversations["friend"]["messages"][0]["text"] == "My exam is tomorrow"

        for field in ("crisis", "token_hash", "context_trail", "emotion", "intent", "strategy", "request_id", "generation"):
            assert f'"{field}"' not in dumped, field
        hashes = client.portal.call(lambda: _hashes())
        assert all(value not in dumped for value in hashes)


async def _hashes():
    async with session.engine.connect() as connection:
        return [row[0] for row in await connection.execute(text("SELECT token_hash FROM auth_sessions"))]


def test_pages_cover_every_entry_once(local_client, monkeypatch):
    monkeypatch.setitem(account_export.PAGE, "diary", 2)
    with local_client() as client:
        seed(client, MINE, "mine", entries=5)
        grant(client)
        titles, cursor, pages = [], None, 0
        while True:
            body = client.get("/account/export/diary", params={"cursor": cursor} if cursor else None).json()
            titles += [item["title"] for item in body["items"]]
            pages += 1
            cursor = body["next_cursor"]
            if not cursor:
                break
        assert sorted(titles) == [f"mine title {number}" for number in range(5)]
        assert pages == 3, "no page is silently cut short"


def test_partner_conversations_need_an_adult_profile_and_are_counted_when_left_out(local_client, fake_models):
    with local_client() as client:
        assert client.put("/profile", json={"preferred_name": "Asha", "age": 30}).status_code == 200
        assert client.post("/chat", json={"persona": "aditya", "message": "Hello"}).status_code == 200
        assert client.put("/profile", json={"preferred_name": "Asha", "age": 16}).status_code == 200
        grant(client)
        body = client.get("/account/export/conversations").json()
        assert body["items"] == [] and body["not_included"] == [{"reason": "adult_profile_required", "conversations": 1}]


@pytest.mark.parametrize("category", list(account_export.CATEGORIES))
def test_an_empty_account_exports_cleanly(local_client, category):
    with local_client() as client:
        grant(client)
        page = client.get(f"/account/export/{category}")
        assert page.status_code == 200 and page.json()["next_cursor"] is None


def test_matches_export_as_the_player_sees_them_without_table_talk_allowances(local_client):
    with local_client() as client:
        made = client.post("/games/matches", json={"game": "tic-tac-toe", "companion": "aarav", "difficulty": "beginner",
                                                   "first": "human", "request_id": "export-match-0001"})
        assert made.status_code == 201, made.text
        grant(client)
        [match] = client.get("/account/export/games").json()["items"]
        assert match["id"] == made.json()["id"] and match["game"] == "tic-tac-toe"
        assert {"chat", "version", "legal_moves", "state"}.isdisjoint(match)
