"""Group Chats rooms: presets, creation, edits, members, pictures, reading, clearing and deletion."""
import asyncio
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.config import settings
from app.core.errors import AppError
from app.db import session
from app.db.models import ChatGroup, ChatGroupMemory, ChatGroupMessage, SavedMemory, utcnow
from app.schemas.groups import GroupCreate
from app.services import groups

ADULT = {"preferred_name": "Asha", "age": 25}
TEEN = {"preferred_name": "Asha", "age": 16}


def create(client, members=("maa", "papa"), name="Study circle", request_id=None, **extra):
    return client.post("/groups", json={"name": name, "members": list(members),
                                        "request_id": request_id or f"req-{uuid4().hex[:12]}", **extra})


def custom(client, **options) -> dict:
    response = create(client, **options)
    assert response.status_code == 201, response.text
    return response.json()


def picture(kind="PNG", size=(64, 48), exif: bytes | None = None) -> bytes:
    buffer = BytesIO()
    image = Image.new("RGB", size, (200, 120, 90))
    options = {"exif": exif} if exif else {}
    image.save(buffer, kind, **options)
    return buffer.getvalue()


def run_db(client, work):
    async def inside():
        async with session.SessionLocal() as db:
            result = await work(db)
            await db.commit()
            return result
    return client.portal.call(inside)


def add_messages(client, group_id, items):
    """Store messages directly: (sender, companion, text) each, numbered after the group's last."""
    async def work(db):
        group = await db.get(ChatGroup, group_id)
        for sender, companion, text in items:
            group.last_seq += 1
            db.add(ChatGroupMessage(id=str(uuid4()), group_id=group_id, epoch=group.epoch, seq=group.last_seq,
                                    sender=sender, companion=companion, text=text, crisis=False, created_at=utcnow(),
                                    status="answered" if sender == "user" else None))
        group.last_message_at = utcnow()
    run_db(client, work)


# --- Rooms ---------------------------------------------------------------------------------

def test_presets_are_made_once_and_a_deleted_preset_never_comes_back(local_client):
    with local_client() as client:
        first = client.get("/groups")
        assert first.status_code == 200
        assert first.headers["Cache-Control"] == "no-store"
        rooms = first.json()
        assert [room["template"] for room in rooms] == ["family", "friends", "career", "weekend"]
        family = next(room for room in rooms if room["template"] == "family")
        assert [member["companion"] for member in family["members"]] == ["maa", "papa", "arjun", "ananya"]
        assert family["can_send"] and family["history_limit"] == settings.group_chat_stored_messages
        assert family["settings"] == {"accents": True, "use_history": True, "remember_details": False}
        assert len(client.get("/groups").json()) == 4

        assert client.delete(f"/groups/{family['id']}").json() == {"ok": True}
        assert sorted(room["template"] for room in client.get("/groups").json()) == ["career", "friends", "weekend"]
        assert client.get(f"/groups/{family['id']}").status_code == 404

        async def marker(db):
            return await db.get(ChatGroup, family["id"])
        row = run_db(client, marker)
        assert (row.status, row.name, row.description, row.settings) == ("deleted", "Family Room", "", {})


def test_listing_without_presets_creates_nothing_and_group_chats_still_makes_them(local_client):
    with local_client() as client:
        async def count(db):
            groups_ = (await db.execute(select(func.count()).select_from(ChatGroup))).scalar_one()
            messages = (await db.execute(select(func.count()).select_from(ChatGroupMessage))).scalar_one()
            details = (await db.execute(select(func.count()).select_from(ChatGroupMemory))).scalar_one()
            return groups_, messages, details

        # Home's list, on a new account: nothing exists, nothing is made, nothing is asked of a model.
        for _ in range(2):
            home = client.get("/groups", params={"presets": "false"})
            assert home.status_code == 200 and home.json() == []
        assert run_db(client, count) == (0, 0, 0)

        # Group Chats' own list still makes the four presets once.
        rooms = client.get("/groups").json()
        assert [room["template"] for room in rooms] == ["family", "friends", "career", "weekend"]
        assert run_db(client, count) == (4, 0, 0)

        # After that, Home sees the same rooms, and still creates nothing (a deleted preset stays deleted).
        family = next(room for room in rooms if room["template"] == "family")
        client.delete(f"/groups/{family['id']}")
        home = client.get("/groups", params={"presets": "false"}).json()
        assert sorted(room["template"] for room in home) == ["career", "friends", "weekend"]
        assert run_db(client, count) == (4, 0, 0)


def test_a_new_group_checks_its_members(local_client):
    with local_client() as client:
        assert create(client, members=("maa",)).json()["code"] == "too_few_companions"
        assert create(client, members=("maa", "papa", "arjun", "ananya", "meera", "aarav", "kabir")).json()["code"] \
            == "too_many_companions"
        assert create(client, members=("maa", "maa")).json()["code"] == "duplicate_companion"
        assert create(client, members=("maa", "stranger")).json()["code"] == "invalid_members"
        assert create(client, members=("maa", "kiara")).status_code == 403     # no adult profile
        assert create(client, members=(), name="   ").status_code == 422
        client.put("/profile", json=TEEN)
        assert create(client, members=("maa", "aditya")).status_code == 403
        client.put("/profile", json=ADULT)
        assert create(client, members=("kiara", "aditya", "maa")).json()["code"] == "one_partner"
        made = custom(client, members=("kiara", "meera"), name="  Late   night  ")
        assert made["name"] == "Late night" and made["icon"] == "people" and made["template"] is None


def test_creating_twice_with_one_request_id_makes_one_group(local_client):
    with local_client() as client:
        first = create(client, request_id="same-request-1")
        again = create(client, request_id="same-request-1")
        assert first.status_code == 201 and again.status_code == 201
        assert again.json()["id"] == first.json()["id"] and again.json()["replayed"] is True
        assert len(client.get("/groups").json()) == 5


def test_the_group_limit_counts_live_groups_only(local_client, monkeypatch):
    monkeypatch.setattr(settings, "group_chat_max_groups", 5)
    with local_client() as client:
        rooms = client.get("/groups").json()
        custom(client)
        refused = create(client)
        assert refused.status_code == 409 and refused.json()["code"] == "group_limit"
        client.delete(f"/groups/{rooms[0]['id']}")      # a deleted preset's marker doesn't count
        custom(client)
        assert len(client.get("/groups").json()) == 5


def test_simultaneous_creations_cannot_pass_the_limit(local_client, monkeypatch):
    monkeypatch.setattr(settings, "group_chat_max_groups", 6)
    with local_client() as client:
        client.get("/groups")

        async def attempt(index):
            async with session.SessionLocal() as db:
                body = GroupCreate(name=f"Group {index}", members=["maa", "papa"], request_id=f"parallel-{index:04d}")
                try:
                    await groups.create_group(db, "integration-user", body)
                    return "made"
                except AppError as error:
                    return error.code

        async def together():
            return await asyncio.gather(*(attempt(index) for index in range(6)))

        outcomes = client.portal.call(together)
        assert outcomes.count("made") == 2 and outcomes.count("group_limit") == 4
        assert len(client.get("/groups").json()) == 6


def test_edits_need_the_current_revision(local_client):
    with local_client() as client:
        group = custom(client)
        changed = client.patch(f"/groups/{group['id']}", json={"revision": 1, "name": "Exam prep",
                                                                "settings": {"accents": False}})
        assert changed.status_code == 200
        body = changed.json()
        assert body["name"] == "Exam prep" and body["revision"] == 2 and body["settings"]["accents"] is False
        stale = client.patch(f"/groups/{group['id']}", json={"revision": 1, "description": "x"})
        assert stale.status_code == 409 and stale.json()["code"] == "version_conflict"
        assert stale.json()["group"]["revision"] == 2
        assert client.patch(f"/groups/{group['id']}", json={"revision": 2, "owner": "x"}).status_code == 422


def test_added_companions_see_only_new_messages_unless_the_user_shares(local_client):
    with local_client() as client:
        group = custom(client)
        add_messages(client, group["id"], [("user", None, "hello"), ("companion", "maa", "hi beta")])
        shared = client.put(f"/groups/{group['id']}/members", json={
            "revision": 1, "members": ["maa", "papa", "arjun", "ananya"], "share_history": ["arjun"]})
        assert shared.status_code == 200, shared.text
        seen = {member["companion"]: member["sees_from_seq"] for member in shared.json()["members"]}
        assert seen == {"maa": 0, "papa": 0, "arjun": 0, "ananya": 3}
        # Sharing is for companions being added, and a group keeps at least two.
        assert client.put(f"/groups/{group['id']}/members", json={
            "revision": 2, "members": ["maa", "papa", "arjun", "ananya"], "share_history": ["maa"]}).status_code == 422
        assert client.put(f"/groups/{group['id']}/members", json={
            "revision": 2, "members": ["maa"]}).json()["code"] == "too_few_companions"
        # Someone who leaves and comes back starts again from now.
        client.put(f"/groups/{group['id']}/members", json={"revision": 2, "members": ["maa", "papa", "ananya"]})
        back = client.put(f"/groups/{group['id']}/members", json={"revision": 3, "members": ["maa", "papa", "ananya", "arjun"]})
        assert {member["companion"]: member["sees_from_seq"] for member in back.json()["members"]}["arjun"] == 3


def test_a_partner_stays_but_is_unavailable_when_the_profile_no_longer_allows_it(local_client):
    with local_client() as client:
        client.put("/profile", json=ADULT)
        group = custom(client, members=("kiara", "meera"))
        client.put("/profile", json=TEEN)
        body = client.get(f"/groups/{group['id']}").json()
        assert {member["companion"]: member["available"] for member in body["members"]} == {"kiara": False, "meera": True}
        assert body["can_send"] is False
        # Kept, not swapped for someone else; adding a companion makes the group usable again.
        fixed = client.put(f"/groups/{group['id']}/members", json={"revision": 1, "members": ["kiara", "meera", "maa"]})
        assert fixed.status_code == 200 and fixed.json()["can_send"] is True


# --- Pictures ------------------------------------------------------------------------------

def test_a_picture_is_re_encoded_without_metadata_and_served_privately(local_client):
    exif = Image.Exif()
    exif[0x010F] = "Camera maker"
    exif[0x8825] = {2: (12.0, 30.0, 0.0)}      # a location
    with local_client() as client:
        group = custom(client)
        upload = client.put(f"/groups/{group['id']}/image", data={"revision": "1"},
                            files={"image": ("me.jpg", picture("JPEG", (1600, 900), exif.tobytes()), "image/jpeg")})
        assert upload.status_code == 200, upload.text
        image = upload.json()["image"]
        assert max(image["width"], image["height"]) == settings.group_image_side and upload.json()["revision"] == 2
        served = client.get(f"/groups/{group['id']}/image")
        assert served.headers["content-type"] == "image/webp"
        assert served.headers["X-Content-Type-Options"] == "nosniff"
        assert served.headers["Cache-Control"] == "private, max-age=86400"
        stored = Image.open(BytesIO(served.content))
        assert stored.format == "WEBP" and not stored.getexif() and "exif" not in stored.info and "xmp" not in stored.info
        with local_client("someone-else") as other:
            assert other.get(f"/groups/{group['id']}/image").status_code == 404
        removed = client.delete(f"/groups/{group['id']}/image", params={"revision": 2})
        assert removed.json()["image"] is None
        assert client.get(f"/groups/{group['id']}/image").status_code == 404


@pytest.mark.parametrize("data, status, code", [
    (b"not a picture at all", 422, "invalid_image"),
    (b"GIF89a" + bytes(40), 422, "invalid_image"),
    (b"\x89PNG\r\n\x1a\n" + bytes(settings.group_image_bytes), 413, "payload_too_large"),
])
def test_bad_pictures_are_refused(local_client, data, status, code):
    with local_client() as client:
        group = custom(client)
        response = client.put(f"/groups/{group['id']}/image", data={"revision": "1"}, files={"image": ("x.png", data, "image/png")})
        assert (response.status_code, response.json()["code"]) == (status, code)
        assert client.get(f"/groups/{group['id']}").json()["revision"] == 1


def test_pictures_too_large_to_decode_safely_are_refused(local_client):
    huge = BytesIO()
    Image.new("1", (9000, 9000)).save(huge, "PNG")      # tiny file, 81 million pixels
    tiny = picture(size=(8, 8))
    gif = BytesIO()
    Image.new("RGB", (40, 40)).save(gif, "GIF")
    with local_client() as client:
        group = custom(client)
        for data in (huge.getvalue(), tiny, gif.getvalue()):
            response = client.put(f"/groups/{group['id']}/image", data={"revision": "1"}, files={"image": ("x", data, "image/png")})
            assert response.status_code == 422 and response.json()["code"] == "invalid_image"


# --- Reading, clearing and deleting ------------------------------------------------------------

def test_messages_page_from_the_newest_and_count_unread_replies(local_client):
    with local_client() as client:
        group = custom(client)
        add_messages(client, group["id"], [("user" if index % 2 == 0 else "companion", None if index % 2 == 0 else "maa",
                                            f"line {index}") for index in range(1, 8)])
        page = client.get(f"/groups/{group['id']}/messages", params={"limit": 3}).json()
        assert [item["text"] for item in page["items"]] == ["line 5", "line 6", "line 7"]
        older = client.get(f"/groups/{group['id']}/messages", params={"limit": 3, "cursor": page["next_cursor"]}).json()
        assert [item["text"] for item in older["items"]] == ["line 2", "line 3", "line 4"]
        assert client.get(f"/groups/{group['id']}/messages", params={"cursor": "abc"}).json()["code"] == "invalid_cursor"
        room = client.get(f"/groups/{group['id']}").json()
        assert room["unread"] == 4 and room["last_message"]["text"] == "line 7"
        assert client.post(f"/groups/{group['id']}/read", json={"seq": room["last_seq"]}).json()["unread"] == 0
        assert client.post(f"/groups/{group['id']}/read", json={"seq": 1}).json()["read_seq"] == room["last_seq"]


def test_other_accounts_cannot_see_or_touch_a_group(local_client):
    with local_client() as client:
        group = custom(client)
    with local_client("someone-else") as other:
        assert group["id"] not in {room["id"] for room in other.get("/groups").json()}
        for method, path, body in (("get", "", None), ("patch", "", {"revision": 1, "name": "Mine"}),
                                   ("delete", "", None), ("get", "/messages", None), ("get", "/memories", None),
                                   ("post", "/read", {"seq": 1}), ("post", "/clear", {"conversation": True}),
                                   ("put", "/members", {"revision": 1, "members": ["maa", "papa"]}),
                                   ("post", "/messages", {"text": "hi", "turn_id": "turn-other-1", "epoch": 1, "base_seq": 0})):
            response = getattr(other, method)(f"/groups/{group['id']}{path}", **({"json": body} if body else {}))
            assert response.status_code == 404, (method, path)
    with local_client() as client:
        assert client.get(f"/groups/{group['id']}").json()["name"] == "Study circle"


def store_memories(client, group_id, quotes):
    async def work(db):
        for index, quote in enumerate(quotes):
            db.add(ChatGroupMemory(id=str(uuid4()), group_id=group_id, kind="goal", content=quote, source_seq=index,
                                   created_at=utcnow(), expires_at=utcnow().replace(year=utcnow().year + 1)))
    run_db(client, work)


def test_clearing_the_conversation_keeps_saved_details_and_starts_a_new_epoch(local_client):
    with local_client() as client:
        group = custom(client)
        add_messages(client, group["id"], [("user", None, "hello"), ("companion", "maa", "hi")])
        store_memories(client, group["id"], ["learn guitar"])
        cleared = client.post(f"/groups/{group['id']}/clear", json={"conversation": True}).json()
        assert cleared["epoch"] == 2 and cleared["unread"] == 0 and cleared["last_message"] is None
        assert cleared["last_seq"] == 2     # numbers keep going up
        assert client.get(f"/groups/{group['id']}/messages").json() == {"items": [], "next_cursor": None, "epoch": 2}
        assert [item["content"] for item in client.get(f"/groups/{group['id']}/memories").json()] == ["learn guitar"]
        assert client.post(f"/groups/{group['id']}/clear", json={}).status_code == 422


def test_saved_details_can_be_listed_deleted_and_cleared(local_client):
    with local_client() as client:
        group = custom(client)
        store_memories(client, group["id"], ["learn guitar", "run a marathon"])
        listed = client.get(f"/groups/{group['id']}/memories").json()
        assert {item["content"] for item in listed} == {"learn guitar", "run a marathon"}
        assert client.delete(f"/groups/{group['id']}/memories/{listed[0]['id']}").json() == {"ok": True}
        assert client.delete(f"/groups/{group['id']}/memories/{listed[0]['id']}").status_code == 404
        add_messages(client, group["id"], [("user", None, "still here")])
        both = client.post(f"/groups/{group['id']}/clear", json={"memories": True}).json()
        assert client.get(f"/groups/{group['id']}/memories").json() == []
        assert both["epoch"] == 1 and len(client.get(f"/groups/{group['id']}/messages").json()["items"]) == 1


def test_deleting_a_group_removes_everything_in_it_and_nothing_else(local_client):
    with local_client() as client:
        group = custom(client)
        add_messages(client, group["id"], [("user", None, "hello"), ("companion", "maa", "hi")])
        store_memories(client, group["id"], ["learn guitar"])
        client.put(f"/groups/{group['id']}/image", data={"revision": "1"}, files={"image": ("a.png", picture(), "image/png")})

        async def private(db):
            db.add(SavedMemory(id="private-1", user_id="integration-user", persona="maa", kind="goal", content="learn tabla",
                               created_at=utcnow(), expires_at=utcnow().replace(year=utcnow().year + 1)))
        run_db(client, private)
        assert client.delete(f"/groups/{group['id']}").status_code == 200

        async def left(db):
            from sqlalchemy import func, select
            from app.db.models import ChatGroupImage, ChatGroupMember
            counts = []
            for model in (ChatGroup, ChatGroupMember, ChatGroupMessage, ChatGroupImage, ChatGroupMemory):
                column = model.id if hasattr(model, "id") else model.group_id
                where = (model.id if model is ChatGroup else model.group_id) == group["id"]
                counts.append(await db.scalar(select(func.count(column)).where(where)))
            return counts, await db.get(SavedMemory, "private-1")
        counts, kept = run_db(client, left)
        assert counts == [0, 0, 0, 0, 0] and kept.content == "learn tabla"
