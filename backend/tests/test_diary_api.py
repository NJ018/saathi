"""My Diary's cloud journal through the API, on a temporary database. Every entry is synthetic.

Covers: off by default, consent, uploads only on request, exact text, idempotent creates, versions and
conflicts, updates that never create, deletion markers, the generation fence (turning off, deleting
everything, markers expiring), limits enforced at once, import reports, export, search and calendar,
account isolation, and no diary text in logs."""
import asyncio
import logging
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.config import settings
from app.core.errors import AppError
from app.db import session
from app.db.models import DiaryEntry, DiarySetting
from app.schemas.diary import EntryCreate
from app.services import diary as service

EXACT = "\n  Aaj mann shaant tha — café, chai ☕\n\n\tदूसरी पंक्ति  👩🏽‍💻\u0301  \n"
PRIVATE = "a synthetic sentence about the jacaranda tree"


@pytest.fixture
def cloud(monkeypatch):
    monkeypatch.setattr(settings, "diary_cloud_enabled", True)


def entry(client_id=None, body="Synthetic writing.", **fields):
    return {"client_id": client_id or f"c-{uuid4().hex[:12]}", "title": "", "body": body, "day": "2026-12-20",
            "mood": "", "tags": [], **fields}


def enable(client):
    response = client.put("/diary/settings", json={"enabled": True, "consent": True})
    assert response.status_code == 200, response.text
    return response.json()


def create(client, generation, expect=201, **fields):
    response = client.post("/diary/entries", json={**entry(**fields), "generation": generation})
    assert response.status_code == expect, response.text
    return response.json()


def rows(client, model=DiaryEntry):
    async def read():
        async with session.SessionLocal() as db:
            return list(await db.scalars(select(model)))
    return client.portal.call(read)


# --- Off by default, consent, nothing uploaded --------------------------------------------------

def test_the_cloud_journal_is_off_by_default_and_needs_the_deployment_flag(local_client):
    with local_client() as client:
        current = client.get("/diary/settings")
        assert current.status_code == 200
        assert current.headers["cache-control"] == "no-store"
        body = current.json()
        assert body["available"] is False and body["enabled"] is False and body["generation"] == 1
        assert body["limits"] == {"body_chars": 50_000, "entries": 1_000, "bytes": 1_048_576, "import_batch": 25,
                                  "marker_days": 30, "discuss_chars": 2_000}
        refused = client.put("/diary/settings", json={"enabled": True, "consent": True})
        assert refused.status_code == 404 and refused.json()["code"] == "diary_unavailable"
        assert client.post("/diary/entries", json={**entry(), "generation": 1}).json()["code"] == "diary_unavailable"
        assert rows(client) == [] and rows(client, DiarySetting) == []
        # Reading and exporting still work, so nothing stored can be stranded.
        assert client.get("/diary/entries").json() == {"items": [], "next_cursor": None}
        assert client.get("/diary/export").json()["entries"] == []


def test_turning_it_on_needs_consent_and_uploads_nothing(local_client, cloud):
    with local_client() as client:
        refused = client.put("/diary/settings", json={"enabled": True})
        assert refused.status_code == 422 and refused.json()["code"] == "diary_consent_required"
        assert client.get("/diary/settings").json()["enabled"] is False
        body = enable(client)
        assert body["enabled"] is True and body["available"] is True and body["consented_at"]
        assert body["entry_count"] == 0 and body["content_bytes"] == 0
        assert rows(client) == []
        assert client.get("/diary/entries").json()["items"] == []


def test_every_route_needs_a_signed_in_account(local_client, cloud):
    with local_client(user_id=None) as client:
        for method, path in (("get", "/diary/settings"), ("get", "/diary/entries"), ("get", "/diary/export"),
                             ("post", "/diary/entries/search"), ("post", "/diary/import"), ("post", "/diary/discuss")):
            response = getattr(client, method)(path, **({"json": {}} if method == "post" else {}))
            assert response.status_code == 401, path


# --- Entries ------------------------------------------------------------------------------------

def test_writing_is_kept_exactly_and_counted_in_utf8_bytes(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation, body=EXACT, title="  आज 🌧️ ", tags=["सुबह", "Late night"], mood="nostalgic")
        assert saved["body"] == EXACT and saved["title"] == "  आज 🌧️ " and saved["mood"] == "nostalgic"
        assert saved["tags"] == ["सुबह", "Late night"] and saved["version"] == 1
        expected = len(EXACT.encode()) + len("  आज 🌧️ ".encode()) + len("सुबह".encode()) + len(b"Late night")
        assert saved["bytes"] == expected
        assert client.get(f"/diary/entries/{saved['id']}").json()["body"] == EXACT
        totals = client.get("/diary/settings").json()
        assert totals["entry_count"] == 1 and totals["content_bytes"] == expected


def test_creating_the_same_entry_again_returns_it_and_a_different_version_is_a_conflict(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        first = create(client, generation, client_id="device-1", body="One")
        again = create(client, generation, expect=200, client_id="device-1", body="One")
        assert again["id"] == first["id"]
        clash = client.post("/diary/entries", json={**entry("device-1", body="Two"), "generation": generation})
        assert clash.status_code == 409 and clash.json()["code"] == "diary_exists"
        assert clash.json()["entry"]["body"] == "One"
        assert len(rows(client)) == 1 and client.get("/diary/settings").json()["entry_count"] == 1


def test_updates_need_the_version_seen_and_never_create(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation, body="Before", mood="calm")
        changed = client.put(f"/diary/entries/{saved['id']}", json={"version": 1, "generation": generation, "body": "After  "})
        assert changed.status_code == 200
        assert changed.json()["body"] == "After  " and changed.json()["mood"] == "calm" and changed.json()["version"] == 2
        retry = client.put(f"/diary/entries/{saved['id']}", json={"version": 1, "generation": generation, "body": "After  "})
        assert retry.status_code == 200 and retry.json()["version"] == 2, "a retry of an applied change is answered"
        stale = client.put(f"/diary/entries/{saved['id']}", json={"version": 1, "generation": generation, "body": "Other"})
        assert stale.status_code == 409 and stale.json()["code"] == "diary_conflict"
        assert stale.json()["entry"]["body"] == "After  "
        missing = client.put(f"/diary/entries/{uuid4()}", json={"version": 1, "generation": generation, "body": "New"})
        assert missing.status_code == 404 and missing.json()["code"] == "diary_not_found"
        assert len(rows(client)) == 1
        null = client.put(f"/diary/entries/{saved['id']}", json={"version": 2, "generation": generation, "body": None})
        assert null.status_code == 422


def test_deleting_leaves_a_marker_without_writing_and_the_entry_isnt_created_again(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation, client_id="device-2", body=PRIVATE, title="Private", tags=["work"], mood="low")
        stale = client.delete(f"/diary/entries/{saved['id']}", params={"version": 9, "generation": generation})
        assert stale.status_code == 409
        assert client.delete(f"/diary/entries/{saved['id']}", params={"version": 1, "generation": generation}).status_code == 200
        [marker] = rows(client)
        assert marker.deleted_at is not None and marker.client_id == "device-2"
        assert (marker.title, marker.body, marker.journal_date, marker.mood, marker.tags, marker.content_bytes) == (
            None, None, None, None, None, 0)
        assert client.get(f"/diary/entries/{saved['id']}").status_code == 410
        again = client.post("/diary/entries", json={**entry("device-2", body=PRIVATE), "generation": generation})
        assert again.status_code == 410 and again.json()["code"] == "diary_deleted"
        assert client.put(f"/diary/entries/{saved['id']}", json={"version": 2, "generation": generation,
                                                                  "body": "x"}).status_code == 410
        assert client.delete(f"/diary/entries/{saved['id']}", params={"version": 2, "generation": generation}).status_code == 200
        totals = client.get("/diary/settings").json()
        assert totals["entry_count"] == 0 and totals["content_bytes"] == 0
        assert client.get("/diary/entries").json()["items"] == []


# --- The generation fence -----------------------------------------------------------------------

def test_turning_it_off_stops_writes_at_once_but_reads_export_and_delete_still_work(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        kept = create(client, generation, body="Kept")
        other = create(client, generation, body="Also kept")
        off = client.put("/diary/settings", json={"enabled": False}).json()
        assert off["enabled"] is False and off["generation"] == generation + 1
        # A save that was on its way before the switch carries the old generation.
        delayed = client.post("/diary/entries", json={**entry(body="Late"), "generation": generation})
        assert delayed.status_code == 409 and delayed.json()["code"] == "diary_sync_changed"
        current = client.post("/diary/entries", json={**entry(body="Late"), "generation": off["generation"]})
        assert current.status_code == 409 and current.json()["code"] == "diary_sync_off"
        edit = client.put(f"/diary/entries/{kept['id']}", json={"version": 1, "generation": off["generation"], "body": "x"})
        assert edit.status_code == 409 and edit.json()["code"] == "diary_sync_off"
        assert [item["body"] for item in client.get("/diary/entries").json()["items"]] == ["Also kept", "Kept"]
        assert len(client.get("/diary/export").json()["entries"]) == 2
        assert client.delete(f"/diary/entries/{other['id']}",
                             params={"version": 1, "generation": off["generation"]}).status_code == 200
        on = enable(client)
        assert on["generation"] == off["generation"], "turning it on again uploads nothing and keeps the generation"
        old = client.put(f"/diary/entries/{kept['id']}", json={"version": 1, "generation": generation, "body": "x"})
        assert old.status_code == 409 and old.json()["code"] == "diary_sync_changed"


def test_deleting_every_cloud_entry_starts_a_new_generation(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        for index in range(3):
            create(client, generation, client_id=f"device-{index}")
        stale = client.delete("/diary/entries", params={"generation": generation + 5})
        assert stale.status_code == 409
        removed = client.delete("/diary/entries", params={"generation": generation}).json()
        assert removed == {"deleted": 3, "generation": generation + 1}
        assert rows(client) == []
        late = client.post("/diary/entries", json={**entry("device-0"), "generation": generation})
        assert late.status_code == 409 and late.json()["code"] == "diary_sync_changed"
        # With the new generation, saving it again is a fresh, explicit choice.
        create(client, removed["generation"], client_id="device-0")


def test_markers_expire_after_30_days_and_a_device_away_longer_cannot_bring_an_entry_back(local_client, cloud, monkeypatch):
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation, client_id="returning", body="Deleted elsewhere")
        assert client.delete(f"/diary/entries/{saved['id']}", params={"version": 1, "generation": generation}).status_code == 200

        # Day 29: the marker still answers a device that was away.
        later = service.utcnow() + timedelta(days=29)
        monkeypatch.setattr(service, "utcnow", lambda: later)
        assert client.get("/diary/settings").json()["generation"] == generation
        before = client.post("/diary/entries", json={**entry("returning"), "generation": generation})
        assert before.status_code == 410

        # Day 31: the marker is gone, so the generation moves on and the old device must refresh.
        expired = later + timedelta(days=2)
        monkeypatch.setattr(service, "utcnow", lambda: expired)
        fresh = client.get("/diary/settings").json()
        assert fresh["generation"] == generation + 1 and rows(client) == []
        returning = client.post("/diary/entries", json={**entry("returning", body="Deleted elsewhere"), "generation": generation})
        assert returning.status_code == 409 and returning.json()["code"] == "diary_sync_changed"
        update = client.put(f"/diary/entries/{saved['id']}", json={"version": 1, "generation": fresh["generation"], "body": "x"})
        assert update.status_code == 404, "an update never becomes a create"
        assert rows(client) == []


def test_startup_removes_expired_markers_for_every_account(local_client, cloud, monkeypatch):
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation)
        client.delete(f"/diary/entries/{saved['id']}", params={"version": 1, "generation": generation})
    expired = service.utcnow() + timedelta(days=31)
    monkeypatch.setattr(service, "utcnow", lambda: expired)
    with local_client() as client:          # the lifespan prunes
        assert rows(client) == []
        assert rows(client, DiarySetting)[0].generation == generation + 1


# --- Limits -------------------------------------------------------------------------------------

def test_long_writing_is_refused_whole_never_cut(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        create(client, generation, body="x" * 50_000)
        too_long = client.post("/diary/entries", json={**entry(body="x" * 50_001), "generation": generation})
        assert too_long.status_code == 422 and too_long.json()["code"] == "diary_entry_too_long"
        assert "x" * 100 not in too_long.text
        blank = client.post("/diary/entries", json={**entry(body=" \n\t "), "generation": generation})
        assert blank.status_code == 422 and blank.json()["code"] == "diary_entry_blank"
        assert [len(row.body) for row in rows(client)] == [50_000]


def test_the_entry_and_byte_limits_hold_and_totals_follow_every_change(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "diary_max_entries", 3)
    monkeypatch.setattr(settings, "diary_max_bytes", 100)
    with local_client() as client:
        generation = enable(client)["generation"]
        first = create(client, generation, body="a" * 40)
        create(client, generation, body="b" * 40)
        full = client.post("/diary/entries", json={**entry(body="c" * 30), "generation": generation})
        assert full.status_code == 409 and full.json()["code"] == "diary_quota_bytes"
        grow = client.put(f"/diary/entries/{first['id']}", json={"version": 1, "generation": generation, "body": "a" * 61})
        assert grow.status_code == 409 and grow.json()["code"] == "diary_quota_bytes"
        shrink = client.put(f"/diary/entries/{first['id']}", json={"version": 1, "generation": generation, "body": "a" * 10})
        assert shrink.status_code == 200
        create(client, generation, body="c" * 30)
        count = client.post("/diary/entries", json={**entry(body="d"), "generation": generation})
        assert count.status_code == 409 and count.json()["code"] == "diary_quota_entries"
        totals = client.get("/diary/settings").json()
        assert totals["entry_count"] == 3 and totals["content_bytes"] == 80
        assert sum(row.content_bytes for row in rows(client)) == 80


def test_the_deployment_wide_budget_refuses_new_writing(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "diary_total_bytes", 50)
    with local_client() as client:
        generation = enable(client)["generation"]
        create(client, generation, body="a" * 40)
        refused = client.post("/diary/entries", json={**entry(body="b" * 20), "generation": generation})
        assert refused.status_code == 507 and refused.json()["code"] == "diary_storage_full"


def test_the_admission_limit_counts_accounts_using_the_cloud_journal(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "diary_max_accounts", 1)
    with local_client("first-account") as client:
        enable(client)
    with local_client("second-account") as client:
        refused = client.put("/diary/settings", json={"enabled": True, "consent": True})
        assert refused.status_code == 409 and refused.json()["code"] == "diary_cloud_full"


def test_simultaneous_saves_cannot_pass_the_limits(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "diary_max_entries", 4)
    with local_client() as client:
        generation = enable(client)["generation"]

        async def attempt(index):
            async with session.SessionLocal() as db:
                try:
                    await service.create(db, "integration-user", EntryCreate(**entry(f"parallel-{index}")), generation)
                    return "saved"
                except AppError as error:
                    return error.code

        async def together():
            return await asyncio.gather(*(attempt(index) for index in range(10)))

        outcomes = client.portal.call(together)
        assert outcomes.count("saved") == 4 and outcomes.count("diary_quota_entries") == 6
        assert len(rows(client)) == 4 and rows(client, DiarySetting)[0].entry_count == 4


async def turn_on(user_id: str) -> int | str:
    from app.schemas.diary import SettingsIn
    async with session.SessionLocal() as db:
        try:
            return (await service.change_settings(db, user_id, SettingsIn(enabled=True, consent=True))).generation
        except AppError as error:
            return error.code


def test_accounts_writing_at_once_cannot_pass_the_deployment_budget(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "diary_total_bytes", 120)          # three entries of 40 bytes, from anyone
    accounts = [f"budget-{index}" for index in range(4)]
    with local_client() as client:
        async def together():
            generations = [await turn_on(user_id) for user_id in accounts]

            async def attempt(user_id, generation):
                async with session.SessionLocal() as db:
                    try:
                        await service.create(db, user_id, EntryCreate(**entry(body="x" * 40)), generation)
                        return "saved"
                    except AppError as error:
                        return error.code

            return await asyncio.gather(*(attempt(user_id, generation) for user_id, generation in
                                          zip(accounts * 2, generations * 2)))

        outcomes = client.portal.call(together)
        assert outcomes.count("saved") == 3 and outcomes.count("diary_storage_full") == 5
        assert sum(row.content_bytes for row in rows(client, DiarySetting)) == 120
        assert sum(row.content_bytes for row in rows(client)) == 120


def test_accounts_turning_it_on_at_once_cannot_pass_the_admission_limit(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "diary_max_accounts", 3)
    with local_client() as client:
        async def together():
            return await asyncio.gather(*(turn_on(f"admit-{index}") for index in range(8)))

        outcomes = client.portal.call(together)
        assert sum(isinstance(item, int) for item in outcomes) == 3 and outcomes.count("diary_cloud_full") == 5
        assert sum(row.sync_enabled for row in rows(client, DiarySetting)) == 3
        admitted = next(row.user_id for row in rows(client, DiarySetting) if row.sync_enabled)

        async def off_then(user_id):
            from app.schemas.diary import SettingsIn
            async with session.SessionLocal() as db:
                await service.change_settings(db, admitted, SettingsIn(enabled=False))
            return await turn_on(user_id)

        # Turned off with nothing stored, an account gives its place up, and a waiting one can take it.
        waiting = next(f"admit-{index}" for index, item in enumerate(outcomes) if item == "diary_cloud_full")
        assert isinstance(client.portal.call(off_then, waiting), int)
        assert client.portal.call(turn_on, admitted) == "diary_cloud_full"


def test_refused_and_failed_writes_take_no_allowance_and_deletes_give_it_back_once(local_client, cloud, monkeypatch):
    monkeypatch.setattr(settings, "diary_max_entries", 3)
    with local_client() as client:
        generation = enable(client)["generation"]
        kept = create(client, generation, client_id="kept", body="k" * 10)
        create(client, generation, client_id="taken", body="t" * 10)
        gone = create(client, generation, client_id="gone", body="g" * 10)
        assert client.delete(f"/diary/entries/{gone['id']}", params={"version": 1, "generation": generation}).status_code == 200

        def totals():
            settings_row = rows(client, DiarySetting)[0]
            live = [row for row in rows(client) if row.deleted_at is None]
            return settings_row.entry_count, settings_row.content_bytes, len(live), sum(row.content_bytes for row in live)

        assert totals() == (2, 20, 2, 20)
        # Every entry here is refused: too long, a different version, deleted before, not a date, or over the limit.
        batch = [entry("long", body="x" * 50_001), entry("taken", body="other"), entry("gone", body="g" * 10),
                 {"client_id": "odd", "body": "x", "day": "not a date"}, entry("fits", body="f" * 5),
                 entry("over", body="o" * 5)]
        report = client.post("/diary/import", json={"generation": generation, "entries": batch}).json()
        statuses = [item["status"] for item in report["results"]]
        assert statuses == ["unsupported", "conflict", "deleted", "unsupported", "imported", "failed"]
        assert report["results"][-1]["code"] == "diary_quota_entries"
        assert totals() == (3, 25, 3, 25), "only the entry that was saved counts"

        # A write that fails after its reservation is rolled back with it.
        async def failing_update():
            from app.schemas.diary import EntryUpdate

            async def broken(*args, **kwargs):
                raise RuntimeError("synthetic failure after the reservation")

            with monkeypatch.context() as patch:
                patch.setattr(service.repository, "change", broken)
                async with session.SessionLocal() as db:
                    with pytest.raises(RuntimeError):
                        await service.update_entry(db, "integration-user", kept["id"],
                                                   EntryUpdate(version=1, generation=generation, body="k" * 400))

        client.portal.call(failing_update)
        assert totals() == (3, 25, 3, 25)
        # Deleting gives the allowance back once; deleting again, or from an old version, gives nothing more.
        stale = client.delete(f"/diary/entries/{kept['id']}", params={"version": 5, "generation": generation})
        assert stale.status_code == 409 and totals() == (3, 25, 3, 25)
        assert client.delete(f"/diary/entries/{kept['id']}", params={"version": 1, "generation": generation}).status_code == 200
        assert totals() == (2, 15, 2, 15)
        assert client.delete(f"/diary/entries/{kept['id']}", params={"version": 1, "generation": generation}).status_code == 200
        assert client.delete(f"/diary/entries/{gone['id']}", params={"version": 1, "generation": generation}).status_code == 200
        assert totals() == (2, 15, 2, 15)


def test_an_import_of_long_multilingual_entries_fits_the_request_limit(local_client, cloud):
    """The browser splits imports by UTF-8 size (768 KiB at most), under the 1 MiB request limit. Five
    entries of 50,000 Devanagari characters are 750,000 bytes of writing, three bytes per character."""
    hindi = ("आज मन शांत था " * 4000)[:50_000]
    batch = [entry(f"hindi-{index}", body=hindi) for index in range(5)]
    with local_client() as client:
        generation = enable(client)["generation"]
        response = client.post("/diary/import", json={"generation": generation, "entries": batch})
        assert response.status_code == 200, response.text
        assert [item["status"] for item in response.json()["results"]] == ["imported"] * 5
        assert response.json()["settings"]["content_bytes"] == 5 * len(hindi.encode())


def test_simultaneous_creates_of_one_entry_save_it_once(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]

        async def attempt():
            async with session.SessionLocal() as db:
                saved, _ = await service.create(db, "integration-user", EntryCreate(**entry("same-device-id")), generation)
                return saved.id

        async def together():
            return await asyncio.gather(*(attempt() for _ in range(5)))

        ids = client.portal.call(together)
        assert len(set(ids)) == 1 and len(rows(client)) == 1
        assert rows(client, DiarySetting)[0].entry_count == 1


# --- Import, export, search, calendar -------------------------------------------------------------

def test_import_reports_each_entry_and_can_be_repeated_safely(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        existing = create(client, generation, client_id="already")
        create(client, generation, client_id="gone")
        gone = [item for item in client.get("/diary/entries").json()["items"] if item["client_id"] == "gone"][0]
        client.delete(f"/diary/entries/{gone['id']}", params={"version": 1, "generation": generation})
        batch = [entry("new-1", body=EXACT, created_ms=1_700_000_000_000), entry("already", body=existing["body"]),
                 entry("already-different", body="Mine"), {"client_id": "odd", "body": "x", "day": "not a date"},
                 entry("gone"), entry("too-long", body="x" * 50_001)]
        client.post("/diary/entries", json={**entry("already-different", body="Theirs"), "generation": generation})
        report = client.post("/diary/import", json={"generation": generation, "entries": batch})
        assert report.status_code == 200, report.text
        statuses = {item["client_id"]: item["status"] for item in report.json()["results"]}
        assert statuses == {"new-1": "imported", "already": "skipped", "already-different": "conflict", "odd": "unsupported",
                            "gone": "deleted", "too-long": "unsupported"}
        odd = next(item for item in report.json()["results"] if item["client_id"] == "odd")
        assert odd["field"] == "day" and "not a date" not in report.text
        imported = next(item for item in report.json()["results"] if item["client_id"] == "new-1")["entry"]
        assert imported["body"] == EXACT and imported["created_at"].startswith("2023-11-14")
        again = client.post("/diary/import", json={"generation": generation, "entries": batch[:2]}).json()
        assert [item["status"] for item in again["results"]] == ["skipped", "skipped"]
        revived = client.post("/diary/import", json={"generation": generation, "entries": [entry("gone", body="Back")],
                                                      "revive": ["gone"]}).json()
        assert revived["results"][0]["status"] == "imported" and revived["results"][0]["entry"]["body"] == "Back"
        assert revived["settings"]["entry_count"] == 4


def test_import_batches_are_bounded_and_stop_cleanly_when_the_journal_changes(local_client, cloud):
    with local_client() as client:
        generation = enable(client)["generation"]
        too_many = client.post("/diary/import", json={"generation": generation, "entries": [entry() for _ in range(26)]})
        assert too_many.status_code == 422 and too_many.json()["code"] == "diary_import_batch"
        client.put("/diary/settings", json={"enabled": False})
        stale = client.post("/diary/import", json={"generation": generation, "entries": [entry()]})
        assert stale.status_code == 409 and stale.json()["code"] == "diary_sync_changed"
        assert rows(client) == []


def test_export_search_and_calendar_cover_only_this_accounts_entries(local_client, cloud):
    with local_client("someone-else") as client:
        enable(client)
        create(client, 1, body="Jacaranda in another account", day="2026-12-05")
    with local_client() as client:
        generation = enable(client)["generation"]
        create(client, generation, body="The JACARANDA bloomed", day="2026-12-05", tags=["family"], mood="good")
        create(client, generation, body="Café visit", day="2026-12-06", tags=["family", "work"])
        create(client, generation, body="Something else", day="2026-11-30")
        search = lambda **body: [item["body"] for item in client.post("/diary/entries/search", json=body).json()["items"]]  # noqa: E731
        assert search(query="jacaranda") == ["The JACARANDA bloomed"]
        assert search(query="cafe\u0301") == ["Café visit"], "matching is NFC and case-insensitive"
        assert search(tags=["family", "work"]) == ["Café visit"]
        assert search(mood="good") == ["The JACARANDA bloomed"]
        assert search(from_day="2026-12-01", to_day="2026-12-05") == ["The JACARANDA bloomed"]
        first = client.post("/diary/entries/search", json={"limit": 2}).json()
        rest = client.post("/diary/entries/search", json={"limit": 2, "cursor": first["next_cursor"]}).json()
        assert [item["body"] for item in first["items"] + rest["items"]] == ["Café visit", "The JACARANDA bloomed", "Something else"]
        calendar = client.get("/diary/calendar", params={"month": "2026-12"}).json()
        assert calendar == {"month": "2026-12", "days": {"2026-12-05": 1, "2026-12-06": 1}}
        exported = client.get("/diary/export").json()
        assert exported["format"] == "saathi-diary" and exported["version"] == 1
        assert [item["body"] for item in exported["entries"]] == ["Café visit", "The JACARANDA bloomed", "Something else"]
        assert all(item["storage"] == "cloud" for item in exported["entries"])
        page = client.get("/diary/entries", params={"limit": 2}).json()
        assert len(page["items"]) == 2 and page["next_cursor"]
        later = client.get("/diary/entries", params={"limit": 2, "cursor": page["next_cursor"]}).json()
        assert [item["body"] for item in later["items"]] == ["Something else"] and later["next_cursor"] is None
        assert client.get("/diary/entries", params={"cursor": "not-a-cursor"}).json()["code"] == "invalid_cursor"


def test_another_accounts_entry_answers_404(local_client, cloud):
    with local_client("owner-account") as client:
        saved = create(client, enable(client)["generation"])
    with local_client() as client:
        generation = enable(client)["generation"]
        assert client.get(f"/diary/entries/{saved['id']}").status_code == 404
        assert client.put(f"/diary/entries/{saved['id']}", json={"version": 1, "generation": generation, "body": "x"}).status_code == 404
        assert client.delete(f"/diary/entries/{saved['id']}", params={"version": 1, "generation": generation}).status_code == 404
    with local_client("owner-account") as client:
        assert client.get(f"/diary/entries/{saved['id']}").status_code == 200


def test_no_diary_text_reaches_the_logs_or_error_bodies(local_client, cloud, caplog):
    caplog.set_level(logging.DEBUG)
    with local_client() as client:
        generation = enable(client)["generation"]
        saved = create(client, generation, body=PRIVATE, title=PRIVATE[:40], tags=["secret-tag"])
        client.put(f"/diary/entries/{saved['id']}", json={"version": 1, "generation": generation, "body": PRIVATE + "!"})
        client.post("/diary/entries/search", json={"query": PRIVATE})
        failed = client.post("/diary/entries", json={**entry(body=PRIVATE, day="2026-13-40"), "generation": generation})
        assert failed.status_code == 422 and PRIVATE not in failed.text
        client.post("/diary/import", json={"generation": generation, "entries": [entry(body=PRIVATE)]})
        client.delete(f"/diary/entries/{saved['id']}", params={"version": 2, "generation": generation})
    text = "\n".join(record.getMessage() + str(getattr(record, "event_fields", "")) for record in caplog.records)
    assert PRIVATE not in text and "secret-tag" not in text and "jacaranda" not in text
