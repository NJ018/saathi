"""The Relax Together session engine on a fake clock: no test waits for real time to pass."""
from datetime import datetime, timedelta, timezone

import pytest

from app.core.errors import AppError
from app.relax import activities, engine
from app.relax.engine import AWAY, COMPLETED, EARLY, ENDED, IDLE, PAUSED, READY, RUNNING, TIMER, USER, WAITING

T0 = datetime(2026, 12, 23, 20, 0, tzinfo=timezone.utc)


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def session(activity: str, **config) -> engine.Snapshot:
    return engine.new(activity, activities.validate(activity, config))


def act(s, action, seconds):
    return engine.apply(s, action, at(seconds))


def started(activity="focus", seconds=0, **config):
    return act(session(activity, **config), "start", seconds).snapshot


# --- Settings -----------------------------------------------------------------------------------

def test_defaults_are_the_approved_ones():
    assert activities.validate("breathing", {}) == {"encouragement": True, "minutes": 5, "inhale": 4, "exhale": 6}
    study = activities.validate("study", {})
    assert (study["work"], study["short_break"], study["long_break"], study["rounds"]) == (25, 5, 15, 4)


@pytest.mark.parametrize("activity, config", [
    ("breathing", {"inhale": 8, "exhale": 5}),          # out shorter than in
    ("breathing", {"minutes": 0}), ("breathing", {"minutes": 31}), ("breathing", {"inhale": 2}),
    ("breathing", {"hold": 4}),                         # no holds, and no unknown settings
    ("focus", {"minutes": 4}), ("focus", {"minutes": 121}),
    ("study", {"long_break": 5}), ("study", {"rounds": 9}), ("study", {"work": 9}),
    ("ambient", {"sound": "thunder"}), ("relaxation", {"script": "x", "minutes": 4}),
    ("story", {"story": "../etc/passwd"}),
])
def test_invalid_settings_are_refused(activity, config):
    if activity == "relaxation" and "script" not in config:
        config["script"] = "body-check-in"
    with pytest.raises(AppError) as caught:
        activities.validate(activity, config)
    assert caught.value.status_code == 422 and caught.value.code == "invalid_settings"


def test_self_paced_activities_have_no_countdown():
    for activity in ("story", "gratitude"):
        config = {"story": "lantern-boat"} if activity == "story" else {}
        assert session(activity, **config).phase_ms is None
    assert session("ambient").phase_ms is None
    assert session("ambient", minutes=20).phase_ms == 20 * 60_000
    assert session("quiet", minutes=10).phase_ms == 600_000


# --- Starting, pausing and resuming ---------------------------------------------------------------

def test_a_new_session_is_ready_and_has_not_started():
    s = session("breathing", minutes=3)
    assert (s.status, s.phase_ms, s.elapsed_ms, s.running_since, s.started_at) == (READY, 180_000, 0, None, None)
    assert engine.remaining(s, at(999)) == 180_000


def test_elapsed_time_comes_from_timestamps():
    result = act(session("breathing", minutes=3), "start", 0)
    assert result.moments == ["start"]
    s = result.snapshot
    assert s.status == RUNNING and s.started_at == T0
    assert engine.elapsed(s, at(61.5)) == 61_500
    assert engine.remaining(s, at(61.5)) == 118_500
    assert engine.remaining(s, at(10_000)) == 0         # never negative


def test_pause_and_resume_count_only_running_time():
    s = act(started("focus", minutes=25), "pause", 600).snapshot
    assert s.status == PAUSED and s.elapsed_ms == 600_000 and s.running_since is None
    assert engine.elapsed(s, at(5_000)) == 600_000      # paused time doesn't count
    s = act(s, "resume", 3_600).snapshot
    assert engine.elapsed(s, at(3_660)) == 660_000
    assert engine.due(s) == at(3_600 + 900)


def test_repeated_actions_change_nothing():
    s = started("focus")
    paused = act(s, "pause", 10).snapshot
    again = act(paused, "pause", 20)
    assert not again.changed and again.snapshot.elapsed_ms == 10_000
    assert not act(s, "resume", 30).changed
    assert not act(s, "start", 30).changed


def test_a_self_paced_activity_cannot_be_paused():
    s = started("gratitude")
    assert s.running_since is None
    with pytest.raises(engine.NotAllowed) as caught:
        act(s, "pause", 5)
    assert caught.value.code == "not_timed"


def test_restart_resets_the_timer_and_keeps_the_same_session():
    s = act(started("breathing", minutes=5), "pause", 120).snapshot
    result = act(s, "restart", 500)
    fresh = result.snapshot
    assert fresh.status == RUNNING and fresh.elapsed_ms == 0 and fresh.running_since == at(500)
    assert fresh.started_at == T0 and result.moments == []       # no second "start" line


def test_ending_reports_the_time_actually_run():
    s = act(started("focus", minutes=25), "end", 400).snapshot
    assert (s.status, s.finished, s.elapsed_ms, s.completed_at) == (ENDED, EARLY, 400_000, at(400))
    assert engine.duration(s, at(9_999)) == 400_000


def test_ending_before_starting_discards_the_session():
    assert act(session("focus"), "end", 5).snapshot.status == engine.DISCARDED


def test_finished_sessions_stay_finished():
    s = act(started("focus"), "end", 10).snapshot
    for action in ("end", "complete", "finish", "pause"):
        assert not act(s, action, 20).changed
    for action in ("start", "resume", "restart", "next"):
        with pytest.raises(engine.NotAllowed) as caught:
            act(s, action, 20)
        assert caught.value.code == "session_finished"


# --- Completion -----------------------------------------------------------------------------------

def test_completion_is_recorded_at_the_due_time_not_when_noticed():
    s = started("breathing", minutes=1)
    early = act(s, "complete", 50)
    assert not early.changed                                     # the page was early: nothing happens
    result = act(s, "complete", 61)
    done = result.snapshot
    assert (done.status, done.finished, done.completed_at, done.elapsed_ms) == (COMPLETED, TIMER, at(60), 60_000)
    assert result.moments == ["complete"]


def test_a_page_a_moment_early_records_nothing_unearned():
    # A fast device clock or a timer fired a little early: the session keeps running, and the reply says
    # how long is left. Nothing is recorded before the server's due time.
    s = started("breathing", minutes=1)
    early = act(s, "complete", 59.9)
    assert not early.changed and early.snapshot.status == RUNNING
    assert engine.remaining(early.snapshot, at(59.9)) == 100
    done = act(s, "complete", 60).snapshot
    assert done.status == COMPLETED and done.completed_at == at(60) and done.elapsed_ms == 60_000


@pytest.mark.parametrize("seconds", [1, 1499, 1499.999])
def test_an_early_complete_never_advances_a_study_phase_or_adds_focus_time(seconds):
    s = study()
    early = act(s, "complete", seconds)
    assert not early.changed
    after = early.snapshot
    assert (after.status, after.state["completed_rounds"], after.state["focus_ms"]) == (RUNNING, 0, 0)
    assert engine.totals(after, at(seconds))[0] == int(seconds * 1000), "only the time actually run so far"


def test_many_completes_finish_at_most_one_round():
    s = act(study(), "complete", 1500).snapshot
    for seconds in (1500, 1500.5, 1501, 9999):
        repeat = act(s, "complete", seconds)
        assert not repeat.changed
    assert s.state["completed_rounds"] == 1 and s.state["focus_ms"] == 1_500_000 and s.status == WAITING


def test_a_throttled_background_tab_cannot_stretch_the_session():
    # The tab's timer fired four minutes late; the record still ends on time.
    done = act(started("focus", minutes=15), "complete", 15 * 60 + 240).snapshot
    assert done.completed_at == at(900) and done.elapsed_ms == 900_000 and done.finished == TIMER


def test_a_duplicate_complete_does_not_complete_twice():
    done = act(started("breathing", minutes=1), "complete", 60).snapshot
    again = act(done, "complete", 61)
    assert not again.changed and again.snapshot.completed_at == at(60)


# --- Restoring after a reload, a closed browser or a sleeping device ------------------------------

def test_reading_soon_after_the_end_counts_as_seen():
    result = engine.reconcile(started("breathing", minutes=1), at(90))
    assert result.snapshot.status == COMPLETED and result.snapshot.finished == TIMER


def test_a_timer_that_ran_out_while_away_says_so():
    result = engine.reconcile(started("focus", minutes=25), at(6 * 3600))      # the laptop slept for hours
    s = result.snapshot
    assert (s.status, s.finished, s.completed_at, s.elapsed_ms) == (COMPLETED, AWAY, at(1500), 1_500_000)


def test_a_paused_session_is_untouched_by_time_passing():
    s = act(started("focus", minutes=25), "pause", 300).snapshot
    assert not engine.reconcile(s, at(86_400)).changed


def test_a_running_session_still_inside_its_time_is_unchanged():
    assert not engine.reconcile(started("focus", minutes=25), at(1_000)).changed


def test_an_untouched_session_is_closed_after_the_idle_period():
    s = act(started("gratitude"), "start", 0).snapshot
    s.updated_at = T0
    week = timedelta(days=7)
    assert not engine.reconcile(s, at(86_400 * 6), week).changed
    closed = engine.reconcile(s, at(86_400 * 8), week).snapshot
    assert (closed.status, closed.finished, closed.completed_at) == (ENDED, IDLE, T0)
    ready = session("focus")
    ready.updated_at = T0
    assert engine.reconcile(ready, at(86_400 * 8), week).snapshot.status == engine.DISCARDED


def test_a_paused_study_round_closed_for_idleness_keeps_its_focus_time():
    s = act(started("study"), "pause", 600).snapshot
    s.updated_at = at(600)
    closed = engine.reconcile(s, at(600 + 86_400 * 8), timedelta(days=7)).snapshot
    assert closed.status == ENDED and closed.state["focus_ms"] == 600_000 and closed.state["completed_rounds"] == 0


# --- Study Together ------------------------------------------------------------------------------

def study(**config):
    return started("study", **config)


def test_a_focus_round_ends_in_a_wait_for_the_break():
    result = act(study(), "complete", 1500)
    s = result.snapshot
    assert s.status == WAITING and s.state["next"] == "short_break"
    assert s.state["completed_rounds"] == 1 and s.state["focus_ms"] == 1_500_000 and s.state["break_ms"] == 0
    assert result.moments == ["break"]


def test_the_break_starts_only_when_asked_and_never_counts_as_focus():
    s = act(study(), "complete", 1500).snapshot
    assert engine.reconcile(s, at(99_999)).changed is False      # waiting: nothing runs on its own
    s = act(s, "next", 2000).snapshot
    assert (s.state["phase"], s.phase_ms, s.status) == ("short_break", 300_000, RUNNING)
    s = act(s, "complete", 2300).snapshot
    assert s.status == WAITING and s.state["next"] == "focus" and s.state["break_ms"] == 300_000
    assert s.state["focus_ms"] == 1_500_000
    s = act(s, "next", 2400).snapshot
    assert (s.state["phase"], s.state["round"], s.phase_ms) == ("focus", 2, 1_500_000)


def test_four_rounds_with_an_optional_long_break():
    s, clock = study(), 0
    for round_number in range(1, 5):
        clock += 1500
        s = act(s, "complete", clock).snapshot
        if round_number < 4:
            s = act(s, "skip_break", clock + 1).snapshot       # straight on to the next round
            clock += 1
    assert s.status == WAITING and s.state["next"] == "long_break" and s.state["completed_rounds"] == 4
    finished = act(s, "finish", clock + 10).snapshot
    assert finished.status == COMPLETED and finished.finished == USER
    assert finished.state["focus_ms"] == 4 * 1_500_000 and finished.state["break_ms"] == 0

    long_break = act(s, "next", clock + 10).snapshot
    assert long_break.state["phase"] == "long_break" and long_break.phase_ms == 900_000
    done = act(long_break, "complete", clock + 10 + 900).snapshot
    assert done.status == COMPLETED and done.state["break_ms"] == 900_000


def test_without_a_long_break_the_last_round_completes_the_session():
    s = act(study(rounds=1, long_break=0), "complete", 1500)
    assert s.snapshot.status == COMPLETED and s.moments == ["complete"]


def test_skipping_a_running_break_keeps_the_break_time_taken():
    s = act(act(study(), "complete", 1500).snapshot, "next", 1500).snapshot
    s = act(s, "skip_break", 1500 + 120).snapshot
    assert s.state["phase"] == "focus" and s.state["round"] == 2 and s.state["break_ms"] == 120_000


def test_ending_mid_round_keeps_real_focus_time_but_no_round():
    s = act(study(), "end", 700).snapshot
    assert s.status == ENDED and s.state["focus_ms"] == 700_000 and s.state["completed_rounds"] == 0


def test_hours_away_close_only_the_running_round_and_never_count_it_as_completed():
    s = engine.reconcile(study(), at(5 * 3600)).snapshot
    assert s.status == WAITING and s.state["round"] == 1
    assert s.state["completed_rounds"] == 0 and s.state["away_rounds"] == 1
    assert s.state["focus_ms"] == 1_500_000 and s.state["break_ms"] == 0       # no breaks or rounds after it
    again = engine.reconcile(s, at(10 * 3600))
    assert not again.changed


def test_a_duplicate_phase_completion_does_not_add_a_round():
    s = act(study(), "complete", 1500).snapshot
    assert not act(s, "complete", 1501).changed
    assert s.state["completed_rounds"] == 1


def test_finish_is_refused_while_rounds_remain():
    s = act(study(), "complete", 1500).snapshot
    with pytest.raises(engine.NotAllowed):
        act(s, "finish", 1600)


def test_phases_are_only_for_study_together():
    with pytest.raises(engine.NotAllowed):
        act(started("focus"), "next", 5)
