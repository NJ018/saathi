"""The cloud mood history through the API, on a temporary database. Every check-in is synthetic.

Covers: off by default and separate from the cloud journal, consent, uploads only on request, exact notes,
idempotent creates, versions and conflicts, updates that never create, deletion markers, the generation
fence, one live Home check-in per day (also when two devices save at once), date and zone checks, limits
enforced at once, import reports, exact summary and calendar numbers with no notes, export, account
isolation, no note text in logs, and no provider request for any of it."""
import asyncio
import logging
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.config import settings
from app.core.errors import AppError
from app.db import session
from app.db.models import MoodCheckin, MoodSetting
from app.schemas.moods import CheckinCreate, SettingsIn
from app.services import moods as service

EXACT = "\n  Thoda thak gaya — chai ☕ ke baad\n\tमन भारी है  👩🏽‍💻\u0301  \n"
PRIVATE = "a synthetic sentence about the gulmohar tree"


@pytest.fixture
def cloud(monkeypatch):
    monkeypatch.setattr(settings, "mood_cloud_enabled", True)


def checkin(client_id=None, mood="calm", day="2026-12-20", recorded_at="2026-12-20T03:30:00Z", time_zone="Asia/Kolkata",
            source="mood-insights", **fields):
    return {"client_id": client_id or f"c-{uuid4().hex[:12]}", "mood": mood, "day": day, "recorded_at": recorded_at,
            "time_zone": time_zone, "source": source, **fields}


def enable(client):
    response = client.put("/moods/settings", json={"enabled": True, "consent": True})
    assert response.status_code == 200, response.text
    return response.json()


def create(client, generation, expect=201, **fields):
    response = client.post("/moods/checkins", json={**checkin(**fields), "generation": generation})
    assert response.status_code == expect, response.text
    return response.json()


def rows(client, model=MoodCheckin):
    async def read():
        async with session.SessionLocal() as db:
            return list(await db.scalars(select(model)))
    return client.portal.call(read)


def page(client, start="2026-12-01", end="2026-12-31", **params):
    response = client.get("/moods/checkins", params={"from": start, "to": end, **params})
    assert response.status_code == 200, response.text
    return response.json()


# --- Off by default, consent, nothing uploaded --------------------------------------------------

def test_the_cloud_mood_history_is_off_by_default_and_needs_the_deployment_flag(local_client):
    with local_client() as client:
        current = client.get("/moods/settings")
        assert current.status_code == 200 and current.headers["cache-control"] == "no-store"
        body = current.json()
        assert body["available"] is False and body["enabled"] is False and body["generation"] == 1
        assert body["limits"] == {"note_chars": 600, "checkins": 2_000, "note_bytes": 262_144, "import_batch": 25,
                                  "marker_days": 30, "discuss_chars": 1_000, "range_days": 366, "page": 200}
        refused = client.put("/moods/settings", json={"enabled": True, "consent": True})
        assert refused.status_code == 404 and refused.json()["code"] == "mood_unavailable"
        assert client.post("/moods/checkins", json={**checkin(), "generation": 1}).json()["code"] == "mood_unavailable"
        assert rows(client) == [] and rows(client, MoodSetting) == []
        # Reading and exporting still work, so nothing stored can be stranded.
        assert page(client) == {"items": [], "next_cursor": None}
        assert client.get("/moods/export").json()["checkins"] == []


def test_turning_it_on_needs_its_own_consent_and_uploads_nothing(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "diary_cloud_enabled", True)
    with local_client() as client:
        assert client.put("/diary/settings", json={"enabled": True, "consent": True}).status_code == 200
        assert client.get("/moods/settings").json()["enabled"] is False, "the cloud journal's consent doesn't cover moods"
        refused = client.put("/moods/settings", json={"enabled": True})
        assert refused.status_code == 422 and refused.json()["code"] == "mood_consent_required"
        body = enable(client)
        assert body["enabled"] is True and body["consented_at"] and body["checkin_count"] == 0 and body["note_bytes"] == 0
        assert rows(client) == [] and page(client)["items"] == []
        client.put("/moods/settings", json={"enabled": False})
        assert client.get("/diary/settings").json()["enabled"] is True, "and turning moods off leaves the journal alone"


def test_every_route_needs_a_signed_in_account(local_client, cloud):
    with local_client(user_id=None) as client:
        for method, path in (("get", "/moods/settings"), ("put", "/moods/settings"), ("get", "/moods/checkins"),
                             ("post", "/moods/checkins"), ("get", "/moods/checkins/x"), ("patch", "/moods/checkins/x"),
                             ("delete", "/moods/checkins/x"), ("delete", "/moods/checkins"), ("post", "/moods/import"),
                             ("get", "/moods/summary"), ("get", "/moods/calendar"), ("get", "/moods/export")):
            response = getattr(client, method)(path, **({"json": {}} if method in ("post", "put", "patch") else {}))
            assert response.status_code == 401, (method, path)


# --- Check-ins ----------------------------------------------------------------------------------

def test_notes_are_kept_exactly_counted_in_utf8_bytes_and_left_out_of_lists(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation, note=EXACT, intensity=4, mood="anxious")
        assert saved["note"] == EXACT and saved["has_note"] is True and saved["intensity"] == 4
        assert saved["note_bytes"] == len(EXACT.encode()) and saved["version"] == 1
        assert saved["day"] == "2026-12-20" and saved["recorded_at"] == "2026-12-20T03:30:00Z"
        assert saved["time_zone"] == "Asia/Kolkata" and saved["source"] == "mood-insights"
        assert client.get(f"/moods/checkins/{saved['id']}").json()["note"] == EXACT
        listed = client.get("/moods/checkins", params={"from": "2026-12-01", "to": "2026-12-31"})
        assert listed.json()["items"][0]["has_note"] is True and "note" not in listed.json()["items"][0]
        assert "Thoda" not in listed.text and "chai" not in listed.text
        plain = create(client, generation)
        assert plain["note"] == "" and plain["has_note"] is False and plain["intensity"] is None, "missing intensity stays missing"
        totals = client.get("/moods/settings").json()
        assert totals["checkin_count"] == 2 and totals["note_bytes"] == len(EXACT.encode())


def test_creating_the_same_check_in_again_returns_it_and_a_different_version_is_a_conflict(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        first = create(client, generation, client_id="device-1", note="One")
        again = create(client, generation, expect=200, client_id="device-1", note="One")
        assert again["id"] == first["id"]
        clash = client.post("/moods/checkins", json={**checkin("device-1", note="Two"), "generation": generation})
        assert clash.status_code == 409 and clash.json()["code"] == "mood_exists" and clash.json()["checkin"]["note"] == "One"
        assert len(rows(client)) == 1 and client.get("/moods/settings").json()["checkin_count"] == 1


def test_moods_notes_and_sources_are_checked(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        refusals = [({"mood": "neutral"}, "mood_unknown"), ({"mood": "anxious", "source": "home"}, "mood_unknown"),
                    ({"note": "😊" * 601}, "mood_note_too_long")]
        for fields, code in refusals:
            response = client.post("/moods/checkins", json={**checkin(**fields), "generation": generation})
            assert response.status_code == 422 and response.json()["code"] == code, fields
        for fields in ({"intensity": 0}, {"intensity": 6}, {"intensity": 2.5}, {"source": "diary"}, {"day": "2026-02-30"}):
            response = client.post("/moods/checkins", json={**checkin(**fields), "generation": generation})
            assert response.status_code == 422, fields
        assert create(client, generation, note="😊" * 600)["note_bytes"] == 2_400, "600 emoji are 600 characters"
        assert "😊" * 50 not in client.post("/moods/checkins", json={**checkin(note="😊" * 601), "generation": generation}).text
        assert len(rows(client)) == 1


def test_a_check_ins_date_must_be_where_and_when_it_was_made(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        good = [
            checkin(day="2026-12-25", recorded_at="2026-12-24T18:40:00Z", time_zone="Asia/Kolkata"),    # 00:10 in Kolkata
            checkin(day="2026-12-24", recorded_at="2026-12-24T18:40:00Z", time_zone="UTC"),
            checkin(day="2026-03-08", recorded_at="2026-03-08T07:01:00Z", time_zone="America/New_York"),  # just after DST starts
            checkin(day="2026-01-01", recorded_at="2025-12-31T10:30:00Z", time_zone="Pacific/Kiritimati"),
            checkin(day="2026-12-25", recorded_at="2026-12-24T11:00:00Z", time_zone=None),               # somewhere on Earth
            checkin(day="2026-12-01", recorded_at=None, time_zone=None, source="legacy-home", mood="good"),
        ]
        for item in good:
            response = client.post("/moods/checkins", json={**item, "generation": generation})
            assert response.status_code == 201, (item, response.text)
        bad = [
            (checkin(day="2026-12-24", recorded_at="2026-12-24T18:40:00Z", time_zone="Asia/Kolkata"), "mood_date"),
            (checkin(day="2026-12-26", recorded_at="2026-12-24T11:00:00Z", time_zone=None), "mood_date"),
            (checkin(recorded_at=None, time_zone=None), "mood_date"),                       # only a legacy check-in has no time
            (checkin(source="legacy-home", recorded_at=None, mood="good"), "mood_date"),    # and then no zone either
            (checkin(recorded_at="2026-12-20T03:30:00"), "mood_date"),                      # a time with no offset
            (checkin(day="1999-12-31", recorded_at="1999-12-31T03:30:00Z"), "mood_date"),
            (checkin(time_zone="Mars/Olympus_Mons"), "mood_time_zone"),
            (checkin(time_zone="../etc/passwd"), "mood_time_zone"),
        ]
        for item, code in bad:
            response = client.post("/moods/checkins", json={**item, "generation": generation})
            assert response.status_code == 422 and response.json()["code"] == code, (item, response.text)
        future = service.utcnow() + timedelta(days=2)
        ahead = checkin(day=future.date().isoformat(), recorded_at=future.isoformat(), time_zone="UTC")
        assert client.post("/moods/checkins", json={**ahead, "generation": generation}).json()["code"] == "mood_date"
        assert len(rows(client)) == len(good)


def test_without_a_zone_database_a_zone_is_named_but_the_date_is_checked_against_the_whole_earth(local_client, cloud, monkeypatch):
    monkeypatch.setattr(service, "known_zones", lambda: frozenset())
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation, day="2026-12-21", recorded_at="2026-12-20T18:40:00Z", time_zone="Asia/Kolkata")
        assert saved["time_zone"] == "Asia/Kolkata"
        refused = client.post("/moods/checkins", json={**checkin(day="2026-12-22", recorded_at="2026-12-20T18:40:00Z"),
                                                       "generation": generation})
        assert refused.json()["code"] == "mood_date"
        assert client.post("/moods/checkins", json={**checkin(time_zone="../x"), "generation": generation}).json()["code"] == "mood_time_zone"


def test_updates_need_the_version_seen_never_create_and_never_move_a_check_in(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation, intensity=2, note="first")
        path = f"/moods/checkins/{saved['id']}"
        edited = client.patch(path, json={"version": 1, "generation": generation, "intensity": None, "note": "later", "mood": "sad"})
        assert edited.status_code == 200, edited.text
        body = edited.json()
        assert (body["mood"], body["intensity"], body["note"], body["version"]) == ("sad", None, "later", 2)
        assert (body["day"], body["recorded_at"], body["source"]) == (saved["day"], saved["recorded_at"], saved["source"])
        retry = client.patch(path, json={"version": 1, "generation": generation, "intensity": None, "note": "later", "mood": "sad"})
        assert retry.status_code == 200 and retry.json()["version"] == 2, "a retry of an applied change gets it back"
        stale = client.patch(path, json={"version": 1, "generation": generation, "note": "stale"})
        assert stale.status_code == 409 and stale.json()["code"] == "mood_conflict" and stale.json()["checkin"]["note"] == "later"
        for fields in ({"day": "2026-12-21"}, {"source": "home"}, {"mood": None}, {"note": None}):
            assert client.patch(path, json={"version": 2, "generation": generation, **fields}).status_code == 422, fields
        retime = client.patch(path, json={"version": 2, "generation": generation, "recorded_at": "2026-12-20T05:00:00Z",
                                          "time_zone": "Asia/Kolkata"})
        assert retime.status_code == 422 and retime.json()["code"] == "mood_date", "only Home re-dates a check-in"
        missing = client.patch("/moods/checkins/not-there", json={"version": 1, "generation": generation, "note": "x"})
        assert missing.status_code == 404 and rows(client)[0].note == "later"


def test_home_takes_the_new_time_when_its_mood_is_chosen_again_on_the_same_day(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        home = create(client, generation, source="home", mood="good", recorded_at="2026-12-20T03:30:00Z")
        path = f"/moods/checkins/{home['id']}"
        changed = client.patch(path, json={"version": 1, "generation": generation, "mood": "tense",
                                           "recorded_at": "2026-12-20T13:00:00Z", "time_zone": "Asia/Kolkata"})
        assert changed.status_code == 200, changed.text
        assert (changed.json()["mood"], changed.json()["recorded_at"], changed.json()["day"]) == ("tense", "2026-12-20T13:00:00Z", "2026-12-20")
        next_day = client.patch(path, json={"version": 2, "generation": generation, "mood": "okay",
                                            "recorded_at": "2026-12-20T19:00:00Z", "time_zone": "Asia/Kolkata"})
        assert next_day.status_code == 422 and next_day.json()["code"] == "mood_date", "a new day is a new Home check-in"
        assert client.patch(path, json={"version": 2, "generation": generation, "mood": "calm"}).json()["code"] == "mood_unknown"


def test_a_day_keeps_one_home_check_in_and_the_second_device_is_asked_to_choose(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        first = create(client, generation, source="home", mood="good", client_id="phone")
        second = client.post("/moods/checkins", json={**checkin("laptop", source="home", mood="low"), "generation": generation})
        assert second.status_code == 409 and second.json()["code"] == "mood_home_exists"
        assert second.json()["checkin"]["client_id"] == "phone"
        legacy = client.post("/moods/checkins", json={**checkin("old", source="legacy-home", mood="low", recorded_at=None,
                                                                 time_zone=None), "generation": generation})
        assert legacy.json()["code"] == "mood_home_exists"
        for index in range(3):
            create(client, generation, client_id=f"detail-{index}")
        create(client, generation, source="home", client_id="tomorrow", mood="okay", day="2026-12-21", recorded_at="2026-12-21T03:30:00Z")
        assert client.delete(f"/moods/checkins/{first['id']}", params={"version": 1, "generation": generation}).status_code == 200
        create(client, generation, source="home", client_id="laptop", mood="low")
        assert sorted(row.client_id for row in rows(client) if row.source == "home") == ["laptop", "tomorrow"]


def test_two_devices_saving_the_days_home_check_in_at_once_keep_one(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]

        async def attempt(index):
            async with session.SessionLocal() as db:
                try:
                    saved, _ = await service.create(db, "integration-user",
                                                    CheckinCreate(**checkin(f"device-{index}", source="home", mood="good")), generation)
                    return saved.client_id
                except AppError as error:
                    return error.code

        async def together():
            return await asyncio.gather(*(attempt(index) for index in range(6)))

        outcomes = client.portal.call(together)
        assert outcomes.count("mood_home_exists") == 5 and len(rows(client)) == 1
        assert rows(client, MoodSetting)[0].checkin_count == 1


def test_simultaneous_creates_of_one_check_in_save_it_once(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]

        async def attempt():
            async with session.SessionLocal() as db:
                saved, _ = await service.create(db, "integration-user", CheckinCreate(**checkin("same-device-id")), generation)
                return saved.id

        async def together():
            return await asyncio.gather(*(attempt() for _ in range(5)))

        assert len(set(client.portal.call(together))) == 1 and len(rows(client)) == 1
        assert rows(client, MoodSetting)[0].checkin_count == 1


def test_a_home_check_in_another_request_saved_a_moment_earlier_counts_as_already_saved(local_client, cloud, monkeypatch):
    # Two devices importing the same Home check-in at once: one looked for its device ID just before the other
    # committed, then found the day's Home check-in. That's this same check-in, not a second one to choose from.
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation, client_id="shared-home", source="home", mood="great")
        real = service.repository.by_client
        looked = []

        async def before_the_other_commit(db, user_id, client_id):
            looked.append(client_id)
            return None if len(looked) == 1 else await real(db, user_id, client_id)

        monkeypatch.setattr(service.repository, "by_client", before_the_other_commit)
        report = client.post("/moods/import", json={"generation": generation,
                                                    "checkins": [checkin("shared-home", source="home", mood="great")]}).json()
        assert [(item["status"], item["checkin"]["id"]) for item in report["results"]] == [("skipped", saved["id"])]
        assert len(rows(client)) == 1 and rows(client, MoodSetting)[0].checkin_count == 1
        # A different Home check-in for that day is still a choice for the user.
        looked.clear()
        other = client.post("/moods/checkins", json={**checkin("laptop", source="home", mood="low"), "generation": generation})
        assert other.status_code == 409 and other.json()["code"] == "mood_home_exists"


def test_deleting_leaves_a_marker_with_nothing_of_the_check_in_and_it_isnt_created_again(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation, client_id="gone", note=PRIVATE, intensity=3, source="home", mood="good")
        stale = client.delete(f"/moods/checkins/{saved['id']}", params={"version": 7, "generation": generation})
        assert stale.status_code == 409
        assert client.delete(f"/moods/checkins/{saved['id']}", params={"version": 1, "generation": generation}).status_code == 200
        marker = rows(client)[0]
        assert marker.deleted_at is not None and marker.client_id == "gone"
        assert (marker.mood, marker.intensity, marker.note, marker.note_bytes, marker.recorded_at, marker.local_date,
                marker.time_zone, marker.source) == (None, None, None, 0, None, None, None, None)
        assert client.get(f"/moods/checkins/{saved['id']}").status_code == 410
        again = client.post("/moods/checkins", json={**checkin("gone", source="home", mood="good"), "generation": generation})
        assert again.status_code == 410 and again.json()["code"] == "mood_deleted"
        edit = client.patch(f"/moods/checkins/{saved['id']}", json={"version": 1, "generation": generation, "note": "x"})
        assert edit.status_code == 410, "an outdated edit never becomes a create"
        assert client.delete(f"/moods/checkins/{saved['id']}", params={"version": 1, "generation": generation}).status_code == 200
        assert client.get("/moods/settings").json()["checkin_count"] == 0


def test_turning_it_off_stops_writes_at_once_but_reads_export_and_delete_still_work(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        kept = create(client, generation, note="Kept")
        other = create(client, generation, note="Also kept")
        off = client.put("/moods/settings", json={"enabled": False}).json()
        assert off["enabled"] is False and off["generation"] == generation + 1
        delayed = client.post("/moods/checkins", json={**checkin(), "generation": generation})
        assert delayed.status_code == 409 and delayed.json()["code"] == "mood_sync_changed"
        current = client.post("/moods/checkins", json={**checkin(), "generation": off["generation"]})
        assert current.status_code == 409 and current.json()["code"] == "mood_sync_off"
        edit = client.patch(f"/moods/checkins/{kept['id']}", json={"version": 1, "generation": off["generation"], "note": "x"})
        assert edit.status_code == 409 and edit.json()["code"] == "mood_sync_off"
        assert len(page(client)["items"]) == 2 and len(client.get("/moods/export").json()["checkins"]) == 2
        assert client.delete(f"/moods/checkins/{other['id']}", params={"version": 1, "generation": off["generation"]}).status_code == 200
        on = enable(client)
        assert on["generation"] == off["generation"], "turning it on again uploads nothing and keeps the generation"
        old = client.patch(f"/moods/checkins/{kept['id']}", json={"version": 1, "generation": generation, "note": "x"})
        assert old.status_code == 409 and old.json()["code"] == "mood_sync_changed"


def test_deleting_every_cloud_check_in_starts_a_new_generation(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        for index in range(3):
            create(client, generation, client_id=f"device-{index}")
        assert client.delete("/moods/checkins", params={"generation": generation + 5}).status_code == 409
        removed = client.delete("/moods/checkins", params={"generation": generation}).json()
        assert removed == {"deleted": 3, "generation": generation + 1} and rows(client) == []
        late = client.post("/moods/checkins", json={**checkin("device-0"), "generation": generation})
        assert late.status_code == 409 and late.json()["code"] == "mood_sync_changed"
        create(client, removed["generation"], client_id="device-0")


def test_markers_expire_and_a_device_away_longer_cannot_bring_a_check_in_back(local_client, cloud, monkeypatch):
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation, client_id="returning")
        assert client.delete(f"/moods/checkins/{saved['id']}", params={"version": 1, "generation": generation}).status_code == 200
        later = service.utcnow() + timedelta(days=29)
        monkeypatch.setattr(service, "utcnow", lambda: later)
        assert client.get("/moods/settings").json()["generation"] == generation
        assert client.post("/moods/checkins", json={**checkin("returning"), "generation": generation}).status_code == 410
        expired = later + timedelta(days=2)
        monkeypatch.setattr(service, "utcnow", lambda: expired)
        fresh = client.get("/moods/settings").json()
        assert fresh["generation"] == generation + 1 and rows(client) == []
        returning = client.post("/moods/checkins", json={**checkin("returning"), "generation": generation})
        assert returning.status_code == 409 and returning.json()["code"] == "mood_sync_changed"
        update = client.patch(f"/moods/checkins/{saved['id']}", json={"version": 1, "generation": fresh["generation"], "note": "x"})
        assert update.status_code == 404 and rows(client) == [], "an update never becomes a create"


def test_startup_removes_expired_markers_for_every_account(local_client, cloud, monkeypatch):
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation)
        client.delete(f"/moods/checkins/{saved['id']}", params={"version": 1, "generation": generation})
    expired = service.utcnow() + timedelta(days=31)
    monkeypatch.setattr(service, "utcnow", lambda: expired)
    with local_client() as client:
        assert rows(client) == [] and rows(client, MoodSetting)[0].generation == generation + 1


# --- Limits -------------------------------------------------------------------------------------

def test_the_check_in_and_note_limits_hold_and_totals_follow_every_change(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "mood_max_checkins", 3)
    monkeypatch.setattr(settings, "mood_max_note_bytes", 100)
    with local_client() as client:
        generation = enable(client)["generation"]
        first = create(client, generation, note="a" * 40)
        create(client, generation, note="b" * 40)
        full = client.post("/moods/checkins", json={**checkin(note="c" * 30), "generation": generation})
        assert full.status_code == 409 and full.json()["code"] == "mood_limit" and full.json()["limit"] == "note_bytes"
        grow = client.patch(f"/moods/checkins/{first['id']}", json={"version": 1, "generation": generation, "note": "a" * 61})
        assert grow.status_code == 409 and grow.json()["code"] == "mood_limit"
        shrink = client.patch(f"/moods/checkins/{first['id']}", json={"version": 1, "generation": generation, "note": "a" * 10})
        assert shrink.status_code == 200
        create(client, generation, note="c" * 30)
        count = client.post("/moods/checkins", json={**checkin(), "generation": generation})
        assert count.status_code == 409 and count.json()["code"] == "mood_limit" and count.json()["limit"] == "checkins"
        totals = client.get("/moods/settings").json()
        assert totals["checkin_count"] == 3 and totals["note_bytes"] == 80
        assert sum(row.note_bytes for row in rows(client)) == 80


def test_the_deployment_wide_limits_refuse_new_check_ins_and_notes(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "mood_total_bytes", 50)
    monkeypatch.setattr(settings, "mood_total_checkins", 3)
    with local_client() as client:
        generation = enable(client)["generation"]
        create(client, generation, note="a" * 40)
        refused = client.post("/moods/checkins", json={**checkin(note="b" * 20), "generation": generation})
        assert refused.status_code == 507 and refused.json()["code"] == "mood_storage_full"
        create(client, generation)
        create(client, generation)
        assert client.post("/moods/checkins", json={**checkin(), "generation": generation}).json()["code"] == "mood_storage_full"


def test_the_admission_limit_counts_accounts_using_the_cloud_mood_history(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "mood_max_accounts", 1)
    with local_client("first-account") as client:
        enable(client)
    with local_client("second-account") as client:
        refused = client.put("/moods/settings", json={"enabled": True, "consent": True})
        assert refused.status_code == 409 and refused.json()["code"] == "mood_cloud_full"


async def turn_on(user_id: str) -> int | str:
    async with session.SessionLocal() as db:
        try:
            return (await service.change_settings(db, user_id, SettingsIn(enabled=True, consent=True))).generation
        except AppError as error:
            return error.code


def test_simultaneous_saves_cannot_pass_the_limits(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "mood_max_checkins", 100)
    monkeypatch.setattr(settings, "mood_max_note_bytes", 16_384)
    with local_client() as client:
        generation = enable(client)["generation"]
        note = "न" * 1_000            # 3,000 bytes: five fit in 16 KiB

        async def attempt(index):
            async with session.SessionLocal() as db:
                try:
                    await service.create(db, "integration-user", CheckinCreate(**checkin(f"parallel-{index}", note=note)), generation)
                    return "saved"
                except AppError as error:
                    return error.code

        async def together():
            return await asyncio.gather(*(attempt(index) for index in range(10)))

        monkeypatch.setattr(settings, "mood_note_chars", 1_000)
        outcomes = client.portal.call(together)
        assert outcomes.count("saved") == 5 and outcomes.count("mood_limit") == 5
        assert rows(client, MoodSetting)[0].note_bytes == 15_000 == sum(row.note_bytes for row in rows(client))


def test_accounts_writing_at_once_cannot_pass_the_deployment_limits(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "mood_total_checkins", 3)
    accounts = [f"budget-{index}" for index in range(4)]
    with local_client() as client:
        async def together():
            generations = [await turn_on(user_id) for user_id in accounts]

            async def attempt(user_id, generation):
                async with session.SessionLocal() as db:
                    try:
                        await service.create(db, user_id, CheckinCreate(**checkin()), generation)
                        return "saved"
                    except AppError as error:
                        return error.code

            return await asyncio.gather(*(attempt(user_id, generation) for user_id, generation in
                                          zip(accounts * 2, generations * 2)))

        outcomes = client.portal.call(together)
        assert outcomes.count("saved") == 3 and outcomes.count("mood_storage_full") == 5
        assert sum(row.checkin_count for row in rows(client, MoodSetting)) == 3 == len(rows(client))


def test_accounts_turning_it_on_at_once_cannot_pass_the_admission_limit(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "mood_max_accounts", 3)
    with local_client() as client:
        async def together():
            return await asyncio.gather(*(turn_on(f"admit-{index}") for index in range(8)))

        outcomes = client.portal.call(together)
        assert sum(isinstance(item, int) for item in outcomes) == 3 and outcomes.count("mood_cloud_full") == 5
        assert sum(row.sync_enabled for row in rows(client, MoodSetting)) == 3


def test_refused_and_failed_writes_take_no_allowance_and_deletes_give_it_back_once(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "mood_max_checkins", 3)
    with local_client() as client:
        generation = enable(client)["generation"]
        kept = create(client, generation, client_id="kept", note="k" * 10)
        create(client, generation, client_id="taken", note="t" * 10)
        gone = create(client, generation, client_id="gone", note="g" * 10)
        assert client.delete(f"/moods/checkins/{gone['id']}", params={"version": 1, "generation": generation}).status_code == 200

        def totals():
            row = rows(client, MoodSetting)[0]
            live = [item for item in rows(client) if item.deleted_at is None]
            return row.checkin_count, row.note_bytes, len(live), sum(item.note_bytes for item in live)

        assert totals() == (2, 20, 2, 20)
        batch = [checkin("long", note="x" * 601), checkin("taken", note="other"), checkin("gone", note="g" * 10),
                 {"client_id": "odd", "mood": "calm", "day": "not a date", "source": "mood-insights"},
                 checkin("fits", note="f" * 5), checkin("over", note="o" * 5)]
        report = client.post("/moods/import", json={"generation": generation, "checkins": batch}).json()
        assert [item["status"] for item in report["results"]] == ["unsupported", "conflict", "deleted", "unsupported", "imported", "failed"]
        assert report["results"][-1]["code"] == "mood_limit"
        assert totals() == (3, 25, 3, 25)

        async def failing_update():
            from app.schemas.moods import CheckinUpdate

            async def broken(*args, **kwargs):
                raise RuntimeError("synthetic failure after the reservation")

            with monkeypatch.context() as patch:
                patch.setattr(service.repository, "change", broken)
                async with session.SessionLocal() as db:
                    with pytest.raises(RuntimeError):
                        await service.update_checkin(db, "integration-user", kept["id"],
                                                     CheckinUpdate(version=1, generation=generation, note="k" * 400))

        client.portal.call(failing_update)
        assert totals() == (3, 25, 3, 25)
        assert client.delete(f"/moods/checkins/{kept['id']}", params={"version": 1, "generation": generation}).status_code == 200
        assert totals() == (2, 15, 2, 15)
        assert client.delete(f"/moods/checkins/{kept['id']}", params={"version": 1, "generation": generation}).status_code == 200
        assert totals() == (2, 15, 2, 15)


# --- Import, export, reading ----------------------------------------------------------------------

def test_import_reports_each_check_in_and_can_be_repeated_safely(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        create(client, generation, client_id="already", note="same")
        gone = create(client, generation, client_id="gone")
        client.delete(f"/moods/checkins/{gone['id']}", params={"version": 1, "generation": generation})
        create(client, generation, client_id="phone-home", source="home", mood="great")
        create(client, generation, client_id="different", note="Theirs")
        batch = [checkin("new-1", note=EXACT, created_ms=1_700_000_000_000), checkin("already", note="same"),
                 checkin("different", note="Mine"), {"client_id": "odd", "mood": "calm", "day": "not a date"},
                 checkin("gone"), checkin("unknown", mood="nostalgic"), checkin("laptop-home", source="home", mood="low"),
                 checkin("legacy", source="legacy-home", mood="good", recorded_at=None, time_zone=None, day="2026-11-02")]
        report = client.post("/moods/import", json={"generation": generation, "checkins": batch})
        assert report.status_code == 200, report.text
        results = {item["client_id"]: item for item in report.json()["results"]}
        assert {key: item["status"] for key, item in results.items()} == {
            "new-1": "imported", "already": "skipped", "different": "conflict", "odd": "unsupported", "gone": "deleted",
            "unknown": "unsupported", "laptop-home": "conflict", "legacy": "imported"}
        assert results["laptop-home"]["code"] == "mood_home_exists" and results["laptop-home"]["checkin"]["client_id"] == "phone-home"
        assert results["different"]["checkin"]["note"] == "Theirs" and results["odd"]["field"] == "day"
        assert results["new-1"]["checkin"]["note"] == EXACT and results["new-1"]["checkin"]["created_at"].startswith("2023-11-14")
        assert "not a date" not in report.text
        again = client.post("/moods/import", json={"generation": generation, "checkins": batch[:2]}).json()
        assert [item["status"] for item in again["results"]] == ["skipped", "skipped"]
        revived = client.post("/moods/import", json={"generation": generation, "checkins": [checkin("gone", note="Back")],
                                                     "revive": ["gone"]}).json()
        assert revived["results"][0]["status"] == "imported" and revived["results"][0]["checkin"]["note"] == "Back"
        assert revived["settings"]["checkin_count"] == 6


def test_import_batches_hold_25_and_stop_cleanly_when_the_history_changes(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        too_many = client.post("/moods/import", json={"generation": generation, "checkins": [checkin() for _ in range(26)]})
        assert too_many.status_code == 422 and too_many.json()["code"] == "mood_import_batch"
        full = client.post("/moods/import", json={"generation": generation, "checkins": [checkin(note="न" * 600) for _ in range(25)]})
        assert full.status_code == 200 and {item["status"] for item in full.json()["results"]} == {"imported"}
        client.put("/moods/settings", json={"enabled": False})
        stale = client.post("/moods/import", json={"generation": generation, "checkins": [checkin()]})
        assert stale.status_code == 409 and stale.json()["code"] == "mood_sync_changed"
        assert len(rows(client)) == 25


def test_summary_counts_check_ins_and_days_separately_with_averages_only_from_three_values(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        made = [("tense", 3, "2026-12-01"), ("tense", 3, "2026-12-01"), ("tense", 4, "2026-12-02"),   # 10/3 = 3.33 -> 3.3
                ("calm", 2, "2026-12-02"), ("calm", None, "2026-12-03"), ("calm", 3, "2026-12-03"),   # two values: no average
                ("sad", 2, "2026-12-04"), ("sad", 2, "2026-12-04"), ("sad", 2, "2026-12-05"), ("sad", 3, "2026-12-05"),  # 9/4 = 2.25 -> 2.3
                ("happy", None, "2026-12-06"), ("calm", 5, "2026-11-30")]                             # outside the range
        for mood, intensity, day in made:
            create(client, generation, mood=mood, intensity=intensity, day=day, recorded_at=f"{day}T03:30:00Z", note=PRIVATE)
        response = client.get("/moods/summary", params={"from": "2026-12-01", "to": "2026-12-31"})
        assert PRIVATE not in response.text
        assert response.json() == {
            "from_day": "2026-12-01", "to_day": "2026-12-31", "checkins": 11, "days": 6, "with_intensity": 9,
            "moods": [{"mood": "tense", "count": 3, "with_intensity": 3, "average_intensity": 3.3},
                      {"mood": "happy", "count": 1, "with_intensity": 0, "average_intensity": None},
                      {"mood": "calm", "count": 3, "with_intensity": 2, "average_intensity": None},
                      {"mood": "sad", "count": 4, "with_intensity": 4, "average_intensity": 2.3}]}
        assert service.average_tenths(5, 2) == 25 and service.average_tenths(7, 3) == 23 and service.average_tenths(8, 3) == 27
        empty = client.get("/moods/summary", params={"from": "2025-01-01", "to": "2025-01-31"}).json()
        assert (empty["checkins"], empty["days"], empty["moods"]) == (0, 0, [])


def test_the_calendar_shows_each_days_latest_check_in_with_its_count_and_no_notes(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        create(client, generation, client_id="old", mood="good", source="legacy-home", recorded_at=None, time_zone=None,
               day="2026-12-10", created_ms=1_766_000_000_000)
        create(client, generation, client_id="morning", mood="tense", day="2026-12-10", recorded_at="2026-12-10T02:00:00Z", note=PRIVATE)
        create(client, generation, client_id="night", mood="calm", day="2026-12-10", recorded_at="2026-12-10T15:00:00Z")
        # Two made at the same moment and created at the same moment: the device ID decides, as on the device.
        create(client, generation, client_id="b", mood="sad", day="2026-12-11", recorded_at="2026-12-11T05:00:00Z", created_ms=1_766_000_000_000)
        create(client, generation, client_id="a", mood="happy", day="2026-12-11", recorded_at="2026-12-11T05:00:00Z", created_ms=1_766_000_000_000)
        create(client, generation, client_id="only-legacy", mood="okay", source="legacy-home", recorded_at=None, time_zone=None,
               day="2026-12-12")
        response = client.get("/moods/calendar", params={"month": "2026-12"})
        assert PRIVATE not in response.text
        assert response.json() == {"month": "2026-12", "days": {
            "2026-12-10": {"mood": "calm", "count": 3, "moods": ["tense", "good", "calm"]},
            "2026-12-11": {"mood": "sad", "count": 2, "moods": ["happy", "sad"]},
            "2026-12-12": {"mood": "okay", "count": 1, "moods": ["okay"]}}}
        assert client.get("/moods/calendar", params={"month": "2026-13"}).status_code == 422


def test_listing_covers_a_bounded_range_in_pages(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        for day in ("2025-12-01", "2025-12-02", "2025-12-02", "2025-12-31", "2026-01-01"):
            create(client, generation, day=day, recorded_at=f"{day}T03:30:00Z")
        first = page(client, "2025-12-01", "2025-12-31", limit=2)
        rest = page(client, "2025-12-01", "2025-12-31", limit=2, cursor=first["next_cursor"])
        assert [item["day"] for item in first["items"] + rest["items"]] == ["2025-12-01", "2025-12-02", "2025-12-02", "2025-12-31"]
        assert rest["next_cursor"] is None
        for start, end in (("2026-01-01", "2027-01-02"), ("2026-12-31", "2026-12-01")):
            response = client.get("/moods/checkins", params={"from": start, "to": end})
            assert response.status_code == 422 and response.json()["code"] == "mood_range"
        assert client.get("/moods/checkins", params={"from": "2026-01-01", "to": "2027-01-01"}).status_code == 200, "366 days"
        assert client.get("/moods/checkins", params={"from": "2026-12-01", "to": "2026-12-31", "cursor": "nope"}).json()["code"] == "invalid_cursor"
        assert client.get("/moods/checkins", params={"from": "2026-12-01", "to": "2026-12-31", "limit": 201}).status_code == 422


def test_export_holds_every_cloud_check_in_with_its_note_in_the_device_format(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        create(client, generation, client_id="with-note", note=EXACT, intensity=5, mood="frustrated")
        create(client, generation, client_id="legacy", mood="good", source="legacy-home", recorded_at=None, time_zone=None)
        exported = client.get("/moods/export").json()
        assert exported["format"] == "saathi-moods" and exported["version"] == 1
        by_id = {item["id"]: item for item in exported["checkins"]}
        assert by_id["with-note"]["note"] == EXACT and by_id["with-note"]["intensity"] == 5
        assert by_id["with-note"]["recordedAt"] == "2026-12-20T03:30:00Z" and by_id["with-note"]["timeZone"] == "Asia/Kolkata"
        assert by_id["legacy"]["recordedAt"] is None and by_id["legacy"]["timeZone"] is None
        assert all(item["storage"] == "cloud" for item in exported["checkins"])


def test_another_accounts_check_in_answers_404_and_its_numbers_stay_its_own(local_client, cloud):
    with local_client("owner-account") as client:
        saved = create(client, enable(client)["generation"], source="home", mood="good")
    with local_client() as client:
        generation = enable(client)["generation"]
        path = f"/moods/checkins/{saved['id']}"
        assert client.get(path).status_code == 404
        assert client.patch(path, json={"version": 1, "generation": generation, "note": "x"}).status_code == 404
        assert client.delete(path, params={"version": 1, "generation": generation}).status_code == 404
        assert page(client)["items"] == [] and client.get("/moods/export").json()["checkins"] == []
        assert client.get("/moods/calendar", params={"month": "2026-12"}).json()["days"] == {}
        assert create(client, generation, source="home", mood="low")["source"] == "home", \
            "another account's Home check-in doesn't hold this account's day"
    with local_client("owner-account") as client:
        assert client.get(f"/moods/checkins/{saved['id']}").status_code == 200


def test_no_note_text_reaches_the_logs_or_error_bodies(local_client, cloud, caplog):
    caplog.set_level(logging.DEBUG)
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation, note=PRIVATE)
        client.patch(f"/moods/checkins/{saved['id']}", json={"version": 1, "generation": generation, "note": PRIVATE + "!"})
        failed = client.post("/moods/checkins", json={**checkin(note=PRIVATE, day="2026-13-40"), "generation": generation})
        assert failed.status_code == 422 and PRIVATE not in failed.text
        long = client.post("/moods/checkins", json={**checkin(note=PRIVATE * 20), "generation": generation})
        assert long.status_code == 422 and PRIVATE not in long.text
        client.post("/moods/import", json={"generation": generation, "checkins": [checkin(note=PRIVATE)]})
        client.delete(f"/moods/checkins/{saved['id']}", params={"version": 2, "generation": generation})
    text = "\n".join(record.getMessage() + str(getattr(record, "event_fields", "")) for record in caplog.records)
    assert PRIVATE not in text and "gulmohar" not in text


def test_no_mood_route_makes_a_provider_request_or_reserves_a_budget(local_client, cloud, monkeypatch):
    from app import llm
    from app.services import usage
    calls = []

    def refuse(name):
        def called(*args, **kwargs):
            calls.append(name)
            raise AssertionError(f"{name} was called")
        return called

    for name in ("chat_model", "judge_model", "guard_model", "group_model", "story_model"):
        monkeypatch.setattr(llm, name, refuse(name))
    monkeypatch.setattr(usage, "reserve", refuse("usage.reserve"))
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation, note="private")
        client.patch(f"/moods/checkins/{saved['id']}", json={"version": 1, "generation": generation, "intensity": 2})
        client.get(f"/moods/checkins/{saved['id']}")
        page(client)
        client.get("/moods/summary", params={"from": "2026-12-01", "to": "2026-12-31"})
        client.get("/moods/calendar", params={"month": "2026-12"})
        client.get("/moods/export")
        client.post("/moods/import", json={"generation": generation, "checkins": [checkin()]})
        client.delete(f"/moods/checkins/{saved['id']}", params={"version": 2, "generation": generation})
        client.delete("/moods/checkins", params={"generation": generation})
        client.put("/moods/settings", json={"enabled": False})
    assert calls == []
