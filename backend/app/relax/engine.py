"""The Relax Together session state machine. Pure: every function takes `now` and changes nothing else.

    ready --start--> running <--pause/resume--> paused
    running --timer reaches zero--> completed       (Study Together: waiting, then the next phase)
    running/paused/waiting --end--> ended           ("Ended early")
    running (self-paced) --finish--> completed

Completed and ended are final. Ending a session that never started discards it. Restart sets an
unfinished session's timer and progress back to the beginning and runs it again; it never reopens a
finished one, so it can't make a second history record.

A timed phase lasts `phase_ms`. It had run `elapsed_ms` before `running_since`, which is set only while it
runs, so the remaining time is always worked out from the server's clock and never counted down. A phase
that ran out is closed at the moment it was due, however late anyone notices. Only one phase is ever
closed that way: Study Together then waits for the user rather than running on through phases nobody
was there for.
"""
from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from app.core.errors import AppError
from app.relax.activities import first_state, phase_length

READY, RUNNING, PAUSED, WAITING, COMPLETED, ENDED = "ready", "running", "paused", "waiting", "completed", "ended"
DISCARDED = "discarded"     # not stored: an ended session that never started is deleted
OPEN = (READY, RUNNING, PAUSED, WAITING)
FINAL = (COMPLETED, ENDED)
ACTIONS = ("start", "pause", "resume", "restart", "end", "complete", "finish", "next", "skip_break")

# How finished sessions say they ended. "away": the timer ran out while no page was open to see it.
TIMER, AWAY, USER, EARLY, IDLE = "timer", "away", "user", "early", "idle"
# A phase found finished longer ago than this was finished while away, not seen ending on a page.
AWAY_AFTER = timedelta(seconds=60)


class NotAllowed(AppError):
    status_code = 409
    code = "action_not_allowed"


@dataclass
class Snapshot:
    activity: str
    config: dict
    status: str = READY
    finished: str | None = None
    state: dict = field(default_factory=dict)
    phase_ms: int | None = None
    elapsed_ms: int = 0
    running_since: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class Result:
    snapshot: Snapshot
    moments: list[str] = field(default_factory=list)    # "start", "break", "complete": times a companion may speak
    changed: bool = True


def new(activity: str, config: dict) -> Snapshot:
    return Snapshot(activity, config, state=first_state(activity), phase_ms=phase_length(activity, config))


def ms(delta: timedelta) -> int:
    return max(0, int(delta.total_seconds() * 1000))


def elapsed(s: Snapshot, now: datetime) -> int:
    """Milliseconds the current phase has run, never more than its length."""
    total = s.elapsed_ms + (ms(now - s.running_since) if s.running_since else 0)
    return min(total, s.phase_ms) if s.phase_ms is not None else total


def remaining(s: Snapshot, now: datetime) -> int | None:
    return None if s.phase_ms is None else s.phase_ms - elapsed(s, now)


def due(s: Snapshot) -> datetime | None:
    """When the running phase runs out, or None if nothing is running against a timer."""
    if s.status != RUNNING or s.phase_ms is None or s.running_since is None:
        return None
    return s.running_since + timedelta(milliseconds=s.phase_ms - s.elapsed_ms)


def timed(s: Snapshot) -> bool:
    return s.phase_ms is not None


def totals(s: Snapshot, now: datetime) -> tuple[int, int]:
    """(focus ms, break ms) for Study Together, counting the phase under way."""
    focus, rest = s.state.get("focus_ms", 0), s.state.get("break_ms", 0)
    if s.activity == "study" and s.status in (RUNNING, PAUSED):
        if s.state["phase"] == "focus":
            focus += elapsed(s, now)
        else:
            rest += elapsed(s, now)
    return focus, rest


def duration(s: Snapshot, now: datetime) -> int | None:
    """Timer time the session has recorded: for Study Together focus and breaks together."""
    if s.activity == "study":
        return sum(totals(s, now))
    return elapsed(s, now) if timed(s) else None


def _stop_clock(s: Snapshot, at: datetime) -> None:
    s.elapsed_ms = elapsed(s, at)
    s.running_since = None


def _finish(s: Snapshot, status: str, how: str, at: datetime) -> None:
    s.status, s.finished, s.completed_at, s.running_since = status, how, at, None


def _bank_phase(s: Snapshot, at: datetime) -> None:
    """Add the Study Together phase under way to its total and stop its clock."""
    _stop_clock(s, at)
    key = "focus_ms" if s.state["phase"] == "focus" else "break_ms"
    s.state[key] += s.elapsed_ms


def _close_phase(s: Snapshot, at: datetime, away: bool) -> list[str]:
    """The running phase reached its end at `at`."""
    s.elapsed_ms, s.running_since = s.phase_ms, None
    if s.activity != "study":
        _finish(s, COMPLETED, AWAY if away else TIMER, at)
        return ["complete"]
    st, cfg = s.state, s.config
    st["focus_ms" if st["phase"] == "focus" else "break_ms"] += s.phase_ms
    if st["phase"] == "focus":
        # A round nobody was there to see end is timer time, not a round the user completed.
        st["away_rounds" if away else "completed_rounds"] += 1
        if st["round"] < cfg["rounds"]:
            st["next"] = "short_break"
        elif cfg["long_break"]:
            st["next"] = "long_break"
        else:
            st["next"] = None
            _finish(s, COMPLETED, AWAY if away else TIMER, at)
            return ["complete"]
        s.status = WAITING
        return ["break"] if st["next"] == "short_break" else []
    if st["phase"] == "short_break":
        st["next"] = "focus"
        s.status = WAITING
        return []
    st["next"] = None                       # the long break, after the last round
    _finish(s, COMPLETED, AWAY if away else TIMER, at)
    return ["complete"]


def _begin_phase(s: Snapshot, phase: str, now: datetime) -> None:
    st, cfg = s.state, s.config
    if phase == "focus":                    # after a break, or skipping one
        st["round"] += 1
    st["phase"], st["next"] = phase, None
    s.phase_ms = {"focus": cfg["work"], "short_break": cfg["short_break"], "long_break": cfg["long_break"]}[phase] * 60_000
    s.elapsed_ms, s.running_since, s.status = 0, now, RUNNING


def reconcile(s: Snapshot, now: datetime, idle_after: timedelta | None = None) -> Result:
    """Bring a stored session up to `now`: close a phase that ran out, and close a session left alone for
    longer than `idle_after`. Reading a session always does this first, so no background worker is needed."""
    s = deepcopy(s)
    if (end := due(s)) and now >= end:
        return Result(s, _close_phase(s, end, away=now - end > AWAY_AFTER))
    if idle_after and s.status in OPEN and s.updated_at and now - s.updated_at > idle_after and not due(s):
        if s.status == READY:
            s.status = DISCARDED
        else:
            if s.activity == "study" and s.status in (RUNNING, PAUSED):
                _bank_phase(s, s.updated_at)
            else:
                _stop_clock(s, s.updated_at)
            _finish(s, ENDED, IDLE, s.updated_at)
        return Result(s)
    return Result(s, changed=False)


def unchanged(s: Snapshot) -> Result:
    return Result(s, changed=False)


def apply(s: Snapshot, action: str, now: datetime) -> Result:
    """Do `action` to a session already reconciled to `now`. Repeating an action that has already
    happened (a second pause, a late `complete`) changes nothing and is not an error."""
    s = deepcopy(s)
    if s.status in FINAL:
        if action in ("end", "complete", "finish", "pause"):
            return unchanged(s)
        raise NotAllowed("This session has finished. Start a new one instead.", code="session_finished")
    handler = HANDLERS.get(action)
    if handler is None:
        raise NotAllowed(f"Unknown action {action!r}.", code="unknown_action", status_code=422)
    return handler(s, now)


def _start(s: Snapshot, now: datetime) -> Result:
    if s.status != READY:
        return unchanged(s)
    s.status, s.started_at = RUNNING, now
    s.running_since = now if timed(s) else None
    return Result(s, ["start"])


def _pause(s: Snapshot, now: datetime) -> Result:
    if not timed(s):
        raise NotAllowed("This activity has no timer to pause.", code="not_timed", status_code=422)
    if s.status != RUNNING:
        return unchanged(s)
    _stop_clock(s, now)
    s.status = PAUSED
    return Result(s)


def _resume(s: Snapshot, now: datetime) -> Result:
    if s.status != PAUSED:
        return unchanged(s)
    s.status, s.running_since = RUNNING, now
    return Result(s)


def _restart(s: Snapshot, now: datetime) -> Result:
    fresh = new(s.activity, s.config)
    fresh.started_at = s.started_at or now
    fresh.status = RUNNING
    fresh.running_since = now if timed(fresh) else None
    fresh.state = {**fresh.state, **{key: value for key, value in s.state.items() if key in ("said", "recent")}}
    return Result(fresh)


def _end(s: Snapshot, now: datetime) -> Result:
    if s.status == READY:
        s.status = DISCARDED
        return Result(s)
    if s.activity == "study" and s.status in (RUNNING, PAUSED):
        _bank_phase(s, now)
    elif timed(s):
        _stop_clock(s, now)
    _finish(s, ENDED, EARLY, now)
    return Result(s)


def _complete(s: Snapshot, now: datetime) -> Result:
    """A page saw the timer reach zero. That only asks the server to look: a phase closes at its due time by
    the server's clock and never earlier, so no request can add time nobody spent or end a phase early.
    The service reconciles before every action, so a phase already due is closed before this runs."""
    end = due(s)
    if end is None or now < end:
        return unchanged(s)             # not running, or early: the reply carries the true remaining time
    return Result(s, _close_phase(s, end, away=False))


def _finish_action(s: Snapshot, now: datetime) -> Result:
    if not timed(s) and s.status == RUNNING:
        _finish(s, COMPLETED, USER, now)
        return Result(s, ["complete"])
    if s.activity == "study" and s.status == WAITING and s.state["next"] == "long_break":
        s.state["next"] = None
        _finish(s, COMPLETED, USER, now)
        return Result(s, ["complete"])
    raise NotAllowed("This session can't be marked as finished yet. End it instead.", code="not_finishable")


def _next(s: Snapshot, now: datetime) -> Result:
    if s.activity != "study":
        raise NotAllowed("Only Study Together has phases.", code="no_phases", status_code=422)
    if s.status != WAITING:
        return unchanged(s)
    _begin_phase(s, s.state["next"], now)
    return Result(s)


def _skip_break(s: Snapshot, now: datetime) -> Result:
    if s.activity != "study":
        raise NotAllowed("Only Study Together has breaks.", code="no_phases", status_code=422)
    st = s.state
    if s.status == WAITING and st["next"] == "short_break":
        _begin_phase(s, "focus", now)
        return Result(s)
    if s.status == WAITING and st["next"] == "long_break":
        return _finish_action(s, now)
    if s.status in (RUNNING, PAUSED) and st["phase"] == "short_break":
        _bank_phase(s, now)
        _begin_phase(s, "focus", now)
        return Result(s)
    if s.status in (RUNNING, PAUSED) and st["phase"] == "long_break":
        _bank_phase(s, now)
        _finish(s, COMPLETED, USER, now)
        return Result(s, ["complete"])
    return unchanged(s)


HANDLERS = {"start": _start, "pause": _pause, "resume": _resume, "restart": _restart, "end": _end,
            "complete": _complete, "finish": _finish_action, "next": _next, "skip_break": _skip_break}


def copy(s: Snapshot, **changes) -> Snapshot:
    return replace(deepcopy(s), **changes)
