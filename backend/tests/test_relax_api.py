"""Relax Together sessions through the API, on a temporary database and a fake server clock."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from app.db import session as database
from app.db.models import RelaxSession, RelaxStory

T0 = datetime(2026, 12, 23, 20, 0, tzinfo=timezone.utc)
ADULT = {"preferred_name": "Asha", "age": 30, "preferred_language": "english"}
TEEN = {"preferred_name": "Asha", "age": 16, "preferred_language": "english"}


@pytest.fixture
def clock(monkeypatch):
    from app.services import relax as service

    class Clock:
        now = T0

        def advance(self, seconds: float) -> None:
            self.now += timedelta(seconds=seconds)

    fake = Clock()
    monkeypatch.setattr(service, "utcnow", lambda: fake.now)
    return fake


def rid() -> str:
    return f"req-{uuid4().hex[:12]}"


def create(client, activity="focus", expect=201, **fields):
    body = {"request_id": rid(), "activity": activity, **fields}
    response = client.post("/relax/sessions", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def act(client, session, action, expect=200):
    response = client.post(f"/relax/sessions/{session['id']}/actions", json={"type": action, "version": session["version"]})
    assert response.status_code == expect, response.text
    return response.json()


def rows(model, **where):
    async def count():
        from sqlalchemy import func, select
        async with database.SessionLocal() as db:
            statement = select(func.count()).select_from(model)
            for key, value in where.items():
                statement = statement.where(getattr(model, key) == value)
            return await db.scalar(statement)
    return count


# --- Catalogue and the zero-request path ---------------------------------------------------------

def test_the_frontend_test_catalogue_is_the_real_one():
    """The frontend's fake Relax server serves this file, so its tests use the real content and limits.
    Regenerate it with the command in docs/RELAX_TOGETHER.md after changing the catalogue."""
    from app.relax import catalog

    fixture = Path(__file__).resolve().parents[2] / "frontend" / "tests" / "relaxCatalog.json"
    assert json.loads(fixture.read_text(encoding="utf-8")) == json.loads(json.dumps(catalog.build()))


def test_the_catalogue_lists_everything_without_asking_a_model(local_client, fake_models):
    with local_client() as client:
        body = client.get("/relax/catalog").json()
    assert [item["id"] for item in body["activities"]] == ["breathing", "story", "ambient", "relaxation", "gratitude",
                                                            "quiet", "focus", "study"]
    assert body["environments"] == ["rainy-window", "peaceful-garden", "cozy-cafe", "mountain-sunset", "moonlit-sky"]
    assert len(body["scripts"]) == 5 and len(body["prompts"]) == 18
    assert body["retention"] == {"history_days": 365, "story_days": 30}
    study = next(item for item in body["activities"] if item["id"] == "study")
    assert study["settings"]["work"] == {"default": 25, "minimum": 10, "maximum": 60, "type": "integer"}
    assert not fake_models["chat"].invoke.called and not fake_models["guard"].invoke.called


def test_deterministic_activities_never_reach_a_model(local_client, fake_models, clock):
    with local_client() as client:
        for activity, config in (("breathing", {}), ("relaxation", {"script": "quiet-lake"}), ("gratitude", {}),
                                 ("focus", {}), ("study", {}), ("ambient", {"minutes": 10}), ("quiet", {})):
            session = create(client, activity, config=config, start=True)
            if session["phase_ms"]:
                session = act(client, session, "pause")
                session = act(client, session, "resume")
            act(client, session, "end")
        client.get("/relax/sessions")
        client.get("/relax/stats")
    assert not fake_models["chat"].invoke.called and not fake_models["guard"].invoke.called


# --- Creating, starting and restoring -------------------------------------------------------------

def test_a_session_runs_on_the_server_clock(local_client, clock):
    with local_client() as client:
        session = create(client, "breathing", config={"minutes": 3})
        assert session["status"] == "ready" and session["remaining_ms"] == 180_000 and session["version"] == 1
        clock.advance(30)
        session = act(client, session, "start")
        assert session["status"] == "running" and session["started_at"].startswith("2026-12-23T20:00:30")
        clock.advance(45.5)
        current = client.get("/relax/sessions/current").json()["session"]
        assert current["id"] == session["id"]
        assert current["elapsed_ms"] == 45_500 and current["remaining_ms"] == 134_500


def test_a_repeated_create_returns_the_first_session(local_client, clock):
    with local_client() as client:
        body = {"request_id": "req-same-1234", "activity": "focus"}
        first = client.post("/relax/sessions", json=body).json()
        second = client.post("/relax/sessions", json=body)
        assert second.status_code == 201 and second.json()["id"] == first["id"]
        assert client.portal.call(rows(RelaxSession)) == 1


def test_only_one_unfinished_session_per_account(local_client, clock):
    with local_client() as client:
        first = create(client, "focus", start=True)
        response = client.post("/relax/sessions", json={"request_id": rid(), "activity": "breathing"})
        assert response.status_code == 409 and response.json()["code"] == "session_open"
        assert response.json()["session"]["id"] == first["id"]
        act(client, first, "end")
        second = create(client, "breathing")
        assert second["id"] != first["id"]


def test_an_expired_session_frees_the_slot_on_its_own(local_client, clock):
    with local_client() as client:
        create(client, "focus", config={"minutes": 5}, start=True)
        clock.advance(3600)
        assert create(client, "breathing")["status"] == "ready"


def test_the_client_cannot_send_owners_times_or_totals(local_client, clock):
    with local_client() as client:
        for extra in ({"user_id": "someone"}, {"elapsed_ms": 9_999}, {"status": "completed"}):
            response = client.post("/relax/sessions", json={"request_id": rid(), "activity": "focus", **extra})
            assert response.status_code == 422
        session = create(client, "focus")
        response = client.post(f"/relax/sessions/{session['id']}/actions",
                               json={"type": "start", "version": 1, "elapsed_ms": 5})
        assert response.status_code == 422


def test_reloading_after_the_browser_closed_shows_the_timer_finished_while_away(local_client, clock):
    with local_client() as client:
        session = create(client, "focus", config={"minutes": 25}, start=True)
        clock.advance(4 * 3600)
        assert client.get("/relax/sessions/current").json() == {"session": None}
        restored = client.get(f"/relax/sessions/{session['id']}").json()
        assert (restored["status"], restored["finished"]) == ("completed", "away")
        assert restored["completed_at"].startswith("2026-12-23T20:25:00")
        assert restored["elapsed_ms"] == 1_500_000
        history = client.get("/relax/sessions").json()["items"]
        assert [(item["id"], item["finished"], item["duration_ms"]) for item in history] == [(session["id"], "away", 1_500_000)]


def test_ending_before_starting_leaves_no_record(local_client, clock):
    with local_client() as client:
        session = create(client, "focus")
        assert act(client, session, "end")["status"] == "discarded"
        assert client.portal.call(rows(RelaxSession)) == 0
        assert client.get(f"/relax/sessions/{session['id']}").status_code == 404


# --- Versions, duplicates and other tabs ----------------------------------------------------------

def test_a_stale_version_gets_the_latest_session(local_client, clock):
    with local_client() as client:
        session = create(client, "focus", start=True)
        clock.advance(60)
        paused = act(client, session, "pause")                  # another tab paused
        response = client.post(f"/relax/sessions/{session['id']}/actions", json={"type": "restart", "version": session["version"]})
        assert response.status_code == 409 and response.json()["code"] == "version_conflict"
        assert response.json()["session"]["version"] == paused["version"]
        assert response.json()["session"]["status"] == "paused"


def test_repeating_an_action_from_a_stale_tab_is_not_an_error(local_client, clock):
    with local_client() as client:
        session = create(client, "focus", start=True)
        clock.advance(60)
        paused = act(client, session, "pause")
        again = act(client, session, "pause")                   # the old version, same intent
        assert again["version"] == paused["version"] and again["elapsed_ms"] == 60_000


def test_completion_is_checked_against_the_server_clock_and_recorded_once(local_client, clock):
    with local_client() as client:
        session = create(client, "breathing", config={"minutes": 1}, start=True)
        clock.advance(30)
        early = act(client, session, "complete")
        assert early["status"] == "running" and early["remaining_ms"] == 30_000
        clock.advance(45)
        done = act(client, early, "complete")
        assert done["status"] == "completed" and done["completed_at"].startswith("2026-12-23T20:01:00")
        again = act(client, early, "complete")                  # a second tab, a moment later
        assert again["version"] == done["version"]
        assert len(client.get("/relax/sessions").json()["items"]) == 1


def test_an_early_complete_records_nothing_and_says_what_is_left(local_client, clock):
    with local_client() as client:
        session = create(client, "breathing", config={"minutes": 1}, start=True)
        clock.advance(59.5)                                      # a device clock half a second fast
        early = act(client, session, "complete")
        assert (early["status"], early["remaining_ms"], early["version"]) == ("running", 500, session["version"])
        assert client.get("/relax/sessions").json()["items"] == [], "no record before the due time"
        assert client.get("/relax/stats").json()["relaxation_ms"] == 0
        clock.advance(0.5)
        done = act(client, early, "complete")
        assert done["status"] == "completed" and done["elapsed_ms"] == 60_000


def test_a_backgrounded_tab_or_a_sleeping_device_never_adds_time(local_client, clock):
    with local_client() as client:
        late = create(client, "focus", config={"minutes": 15}, start=True)
        clock.advance(15 * 60 + 40)                              # a throttled background tab, 40 s late
        done = act(client, late, "complete")
        assert (done["status"], done["finished"], done["elapsed_ms"]) == ("completed", "timer", 900_000)
        assert done["completed_at"].startswith("2026-12-23T20:15:00")
        slept = create(client, "focus", config={"minutes": 15}, start=True)
        clock.advance(3 * 3600)                                  # the laptop slept through the end
        woke = act(client, slept, "complete")
        assert (woke["finished"], woke["elapsed_ms"]) == ("away", 900_000)
        assert client.get("/relax/stats").json()["focus_ms"] == 1_800_000, "two 15-minute timers, nothing more"


def test_several_tabs_completing_the_same_round_finish_it_once(local_client, clock):
    with local_client() as client:
        session = create(client, "study", config={"work": 10, "short_break": 3, "rounds": 2, "long_break": 0}, start=True)
        clock.advance(600)
        answers = [act(client, session, "complete") for _ in range(3)]
        assert {answer["version"] for answer in answers} == {session["version"] + 1}
        assert answers[-1]["progress"]["completed_rounds"] == 1 and answers[-1]["progress"]["focus_ms"] == 600_000
        assert act(client, answers[-1], "next")["progress"]["phase"] == "short_break"
        stale = act(client, answers[0], "pause", expect=409)     # a tab that hadn't seen the break start
        assert stale["code"] == "version_conflict" and stale["session"]["progress"]["phase"] == "short_break"
        assert stale["session"]["status"] == "running"


def test_a_tab_that_loses_the_race_to_close_an_expired_session_shows_the_closed_one(local_client, clock):
    """Two tabs load an expired session before either saves it, so the second save matches no row. That
    tab must show the first one's result. It used to read `row.id` after the rollback had expired it,
    which fails outside SQLAlchemy's async context (MissingGreenlet) and became a 500."""
    from app.services import relax as service

    with local_client() as client:
        session = create(client, "focus", config={"minutes": 5}, start=True)
        clock.advance(3 * 3600)

        async def race():
            async with database.SessionLocal() as first, database.SessionLocal() as second:
                late = await service.owned(second, "integration-user", session["id"])    # loaded, not yet saved
                won = await service.read(first, "integration-user", session["id"])
                lost = await service.refreshed(second, "integration-user", late, None, clock.now)
                return won, lost.status, lost.version

        won, status, version = client.portal.call(race)
        assert (won.status, won.finished, won.version) == ("completed", "away", session["version"] + 1)
        assert (status, version) == ("completed", won.version)


def test_a_session_still_in_use_is_not_closed_as_idle(local_client, clock):
    with local_client() as client:
        session = create(client, "story", config={"story": "paper-boat"}, start=True)
        for page in (1, 2):
            clock.advance(6 * 86_400)
            session = client.patch(f"/relax/sessions/{session['id']}",
                                   json={"version": session["version"], "bookmark": page}).json()
            assert session["status"] == "running"
        clock.advance(7 * 86_400 + 1)
        assert client.get("/relax/sessions/current").json() == {"session": None}
        assert client.get("/relax/sessions").json()["items"][0]["finished"] == "idle"
        paused = act(client, create(client, "breathing", config={"minutes": 10}, start=True), "pause")
        clock.advance(8 * 86_400)
        record = client.get(f"/relax/sessions/{paused['id']}").json()
        assert (record["status"], record["finished"], record["elapsed_ms"]) == ("ended", "idle", 0)


def test_study_together_waits_for_the_user_between_phases(local_client, clock):
    with local_client() as client:
        session = create(client, "study", config={"work": 10, "short_break": 3, "rounds": 2, "long_break": 0}, start=True)
        clock.advance(600)
        waiting = act(client, session, "complete")
        assert waiting["status"] == "waiting" and waiting["progress"]["next"] == "short_break"
        clock.advance(7200)                                     # nothing runs while waiting
        still = client.get(f"/relax/sessions/{session['id']}").json()
        assert still["status"] == "waiting" and still["progress"]["completed_rounds"] == 1
        second = act(client, still, "skip_break")
        assert second["progress"]["round"] == 2 and second["status"] == "running"
        clock.advance(600)
        done = act(client, second, "complete")
        assert done["status"] == "completed" and done["progress"]["focus_ms"] == 1_200_000
        assert done["progress"]["break_ms"] == 0


# --- Accounts and companions ---------------------------------------------------------------------

def test_another_account_cannot_see_or_change_a_session(local_client, clock):
    with local_client() as client:
        session = create(client, "focus", start=True)
    with local_client("someone-else") as other:
        assert other.get(f"/relax/sessions/{session['id']}").status_code == 404
        assert other.post(f"/relax/sessions/{session['id']}/actions", json={"type": "pause", "version": 1}).status_code == 404
        assert other.patch(f"/relax/sessions/{session['id']}", json={"version": 1, "environment": "moonlit-sky"}).status_code == 404
        assert other.delete(f"/relax/sessions/{session['id']}").status_code == 404
        assert other.get("/relax/sessions/current").json() == {"session": None}
        # The same request ID belongs to each account separately.
        create(other, "focus")


def test_partner_companions_need_an_adult_profile(local_client, clock):
    with local_client() as client:
        response = client.post("/relax/sessions", json={"request_id": rid(), "activity": "quiet", "companion": "kiara"})
        assert response.status_code == 403
        client.put("/profile", json=TEEN)
        assert client.post("/relax/sessions", json={"request_id": rid(), "activity": "quiet", "companion": "aditya"}).status_code == 403
        client.put("/profile", json=ADULT)
        session = create(client, "quiet", companion="kiara")
        assert session["companion_available"] is True
        client.put("/profile", json=TEEN)                       # checked again when the session is read
        restored = client.get(f"/relax/sessions/{session['id']}").json()
        assert restored["companion_available"] is False and restored["encouragement"] is None
        response = client.post(f"/relax/sessions/{session['id']}/encourage", json={"version": restored["version"]})
        assert response.status_code == 409 and response.json()["code"] == "no_companion"


def test_an_unknown_companion_is_refused(local_client, clock):
    with local_client() as client:
        assert client.post("/relax/sessions", json={"request_id": rid(), "activity": "focus", "companion": "nobody"}).status_code == 404


def test_encouragement_can_be_turned_off(local_client, clock):
    with local_client() as client:
        session = create(client, "focus", companion="maa", config={"encouragement": False}, start=True)
        assert session["encouragement"] is None
        response = client.post(f"/relax/sessions/{session['id']}/encourage", json={"version": session["version"]})
        assert response.status_code == 409 and response.json()["code"] == "encouragement_off"


# --- Settings and content -------------------------------------------------------------------------

def test_content_must_exist(local_client, clock):
    with local_client() as client:
        for activity, config, code in (("relaxation", {"script": "no-such-script"}, "script_unavailable"),
                                       ("gratitude", {"prompt": "no-such-prompt"}, "prompt_unavailable"),
                                       ("story", {"story": "no-such-story"}, "story_unavailable")):
            response = client.post("/relax/sessions", json={"request_id": rid(), "activity": activity, "config": config})
            assert response.status_code == 404 and response.json()["code"] == code
        response = client.post("/relax/sessions", json={"request_id": rid(), "activity": "focus", "config": {"minutes": 500}})
        assert response.status_code == 422 and response.json()["code"] == "invalid_settings"


def test_changing_the_scene_never_touches_the_timer(local_client, clock):
    with local_client() as client:
        session = create(client, "focus", config={"minutes": 25}, start=True)
        clock.advance(120)
        changed = client.patch(f"/relax/sessions/{session['id']}", json={"version": session["version"], "environment": "moonlit-sky",
                                                                          "sound": "ocean"}).json()
        assert changed["environment"] == "moonlit-sky" and changed["config"]["sound"] == "ocean"
        assert changed["status"] == "running" and changed["elapsed_ms"] == 120_000 and changed["phase_ms"] == 1_500_000


def test_settings_that_dont_belong_to_the_activity_are_refused(local_client, clock):
    with local_client() as client:
        breathing = create(client, "breathing", start=True)
        for change in ({"sound": "rain"}, {"bookmark": 2}, {"step": 1}, {"language": "hindi"}):
            response = client.patch(f"/relax/sessions/{breathing['id']}", json={"version": breathing["version"], **change})
            assert response.status_code == 422, change
        act(client, breathing, "end")
        relaxing = create(client, "relaxation", config={"script": "evening-wind-down"}, start=True)
        moved = client.patch(f"/relax/sessions/{relaxing['id']}", json={"version": relaxing["version"], "step": 99,
                                                                         "language": "hindi"}).json()
        assert moved["progress"]["step"] == 9 and moved["language"] == "hindi" and moved["elapsed_ms"] == 0


def test_a_finished_session_cannot_be_changed(local_client, clock):
    with local_client() as client:
        session = act(client, create(client, "focus", start=True), "end")
        response = client.patch(f"/relax/sessions/{session['id']}", json={"version": session["version"], "environment": "moonlit-sky"})
        assert response.status_code == 409 and response.json()["code"] == "session_finished"
        assert act(client, session, "restart", expect=409)["code"] == "session_finished"


# --- History, statistics, deletion and retention ---------------------------------------------------

def test_history_and_statistics_come_from_records_only(local_client, clock):
    with local_client() as client:
        assert client.get("/relax/stats").json()["completed"] == 0
        focus = create(client, "focus", config={"minutes": 15}, start=True)
        clock.advance(900)
        act(client, focus, "complete")
        breathing = create(client, "breathing", config={"minutes": 5}, start=True)
        clock.advance(100)
        act(client, breathing, "end")
        clock.advance(60)                    # finished later, so the newest-first order doesn't rest on a tie
        gratitude = create(client, "gratitude", start=True)
        act(client, gratitude, "finish")
        stats = client.get("/relax/stats").json()
        assert (stats["completed"], stats["ended_early"]) == (2, 1)
        assert stats["focus_ms"] == 900_000 and stats["relaxation_ms"] == 100_000
        assert {item["activity"]: item["sessions"] for item in stats["by_activity"]} == {"breathing": 1, "gratitude": 1, "focus": 1}
        items = client.get("/relax/sessions", params={"limit": 2}).json()
        assert [item["activity"] for item in items["items"]] == ["gratitude", "breathing"] and items["next_cursor"]
        later = client.get("/relax/sessions", params={"limit": 2, "cursor": items["next_cursor"]}).json()
        assert [item["activity"] for item in later["items"]] == ["focus"]
        assert later["items"][0]["focus_ms"] == 900_000


def test_records_can_be_deleted_one_at_a_time_or_all_at_once(local_client, clock):
    with local_client() as client:
        first = act(client, create(client, "focus", start=True), "end")
        act(client, create(client, "focus", start=True), "end")
        open_one = create(client, "breathing", start=True)
        assert client.delete(f"/relax/sessions/{first['id']}").status_code == 200
        assert client.delete("/relax/sessions").json() == {"deleted": 1}
        assert client.get("/relax/sessions").json()["items"] == []
        assert client.get("/relax/sessions/current").json()["session"]["id"] == open_one["id"]


def test_an_abandoned_session_is_closed_after_a_week(local_client, clock):
    with local_client() as client:
        session = create(client, "gratitude", start=True)
        clock.advance(8 * 86_400)
        assert client.get("/relax/sessions/current").json() == {"session": None}
        item = client.get("/relax/sessions").json()["items"][0]
        assert (item["id"], item["status"], item["finished"]) == (session["id"], "ended", "idle")


def test_startup_removes_only_expired_records_and_stories(local_client, monkeypatch):
    from app.services import relax as service
    now = datetime.now(timezone.utc)
    old, recent = now - timedelta(days=400), now - timedelta(days=10)

    async def seed():
        async with database.SessionLocal() as db:
            for name, status, completed, slot in (("old", "completed", old, None), ("recent", "ended", recent, None),
                                                  ("open", "paused", None, 1)):
                db.add(RelaxSession(id=name, user_id="integration-user", activity="focus", environment="rainy-window",
                                    language="english", status=status, config={}, state={}, phase_ms=60_000,
                                    open_slot=slot, completed_at=completed, created_at=old, updated_at=completed or now))
            for name, expires in (("gone", now - timedelta(days=1)), ("kept", now + timedelta(days=5))):
                db.add(RelaxStory(id=name, user_id="integration-user", status="accepted", language="english", theme="moon",
                                  ages="all", title="T", paragraphs=["p"], request_id=f"req-{name}-123",
                                  created_at=now, expires_at=expires))
            await db.commit()
            return await service.prune_expired(db)

    with local_client() as client:
        assert client.portal.call(seed) == (1, 1)
        assert client.portal.call(rows(RelaxSession)) == 2
        assert client.portal.call(rows(RelaxStory, id="kept")) == 1
