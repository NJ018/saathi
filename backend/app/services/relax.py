"""Relax Together sessions: creation, actions, restoration, history, statistics and retention.

The server owns the clock. Clients send what the user did (start, pause, a bookmark) with the version
they last saw; times, totals and owners come from the server's records. Reading a session reconciles it
first (app.relax.engine.reconcile), so a timer that ran out while every page was closed is closed at the
moment it was due, and nothing runs in the background.

* One unfinished session per account. The database enforces it with the unique (user_id, open_slot),
  and creating a session while another is open answers 409 `session_open` with that session, so the page
  can offer to resume or end it.
* Every change goes through the version column. A change from a stale version answers 409
  `version_conflict` with the latest session. Repeating an action that has already happened returns the
  session unchanged, so a second tab's pause or `complete` never makes a second record.
* Nothing here calls a model, and no session holds text the user wrote: reflections, focus intentions
  and quiet conversations stay on the user's device.
"""
import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.config import settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.logging import log_event
from app.core.pagination import PageParams
from app.db.models import RelaxSession, User, utcnow
from app.personas.registry import CHARACTERS
from app.relax import activities, content, encouragement, engine
from app.repositories import relax as repository
from app.schemas.common import Page
from app.schemas.relax import (ActionIn, ActivityCount, Encouragement, SessionCreate, SessionOut, SessionPatch,
                               SessionSummary, StatsOut, StoryState)
from app.services import eligibility

logger = logging.getLogger(__name__)
RELAXING = {"breathing", "relaxation", "ambient", "quiet"}     # timer time counted as relaxation time


class SessionConflict(ConflictError):
    """409 carrying the latest session, so the page can redraw without another request."""

    def __init__(self, detail: str, code: str, latest: SessionOut):
        super().__init__(detail, code=code, extra={"session": latest.model_dump(mode="json")})


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def idle_after() -> timedelta:
    return timedelta(days=settings.relax_idle_days)


def snapshot(row: RelaxSession) -> engine.Snapshot:
    return engine.Snapshot(
        activity=row.activity, config=dict(row.config), status=row.status, finished=row.finished,
        state=dict(row.state), phase_ms=row.phase_ms, elapsed_ms=row.elapsed_ms,
        running_since=as_utc(row.running_since), started_at=as_utc(row.started_at),
        completed_at=as_utc(row.completed_at), updated_at=as_utc(row.updated_at))


def store(row: RelaxSession, s: engine.Snapshot, now: datetime) -> None:
    row.config, row.state = dict(s.config), dict(s.state)
    row.status, row.finished = s.status, s.finished
    row.phase_ms, row.elapsed_ms, row.running_since = s.phase_ms, s.elapsed_ms, s.running_since
    row.started_at, row.completed_at = s.started_at, s.completed_at
    row.open_slot = 1 if s.status in engine.OPEN else None
    row.updated_at = now


def companion_ok(key: str | None, profile: User | None) -> bool:
    character = CHARACTERS.get(key or "")
    return character is not None and not (character.category.adults_only and not eligibility.is_adult(profile))


def speak(s: engine.Snapshot, companion: str | None, profile: User | None, moments: list[str], seed: str) -> None:
    """Choose the companion's local line for the most important moment just reached, if it has one."""
    if not moments or not s.config.get("encouragement") or not companion_ok(companion, profile):
        return
    moment = next(item for item in ("complete", "break", "requested", "start") if item in moments)
    recent = list(s.state.get("recent", []))
    if line := encouragement.pick(companion, moment, recent, seed):
        said = s.state.get("said") or {}
        s.state["said"] = {"line": line, "moment": moment, "seq": said.get("seq", 0) + 1}
        s.state["recent"] = (recent + [line])[-encouragement.RECENT_LIMIT:]


# --- Content and stories -------------------------------------------------------------------------

def unavailable_language(languages: tuple[str, ...] | list[str]) -> AppError:
    return AppError("This isn't available in that language yet.", code="language_unavailable", status_code=422,
                    extra={"languages": list(languages)})


async def check_content(db: AsyncSession, user_id: str, activity: str, config: dict, language: str,
                        now: datetime) -> None:
    """The story, script or prompt a session names exists for this account and in its language."""
    if activity == "story":
        if curated := content.stories().get(config["story"]):
            if language not in curated.languages:
                raise unavailable_language(curated.languages)
            return
        story = await repository.story(db, user_id, config["story"])
        if story is None or story.status != "accepted" or as_utc(story.expires_at) <= now:
            raise NotFoundError("That story is no longer available.", code="story_unavailable")
        if language != story.language:
            raise unavailable_language([story.language])
    elif activity == "relaxation" and config["script"] not in content.scripts():
        raise NotFoundError("That relaxation script doesn't exist.", code="script_unavailable")
    elif activity == "gratitude" and config.get("prompt") and config["prompt"] not in content.prompts():
        raise NotFoundError("That reflection prompt doesn't exist.", code="prompt_unavailable")


async def story_state(db: AsyncSession, user_id: str, row: RelaxSession, now: datetime) -> StoryState | None:
    if row.activity != "story":
        return None
    story_id = row.config.get("story", "")
    if curated := content.stories().get(story_id):
        title = curated.title.get(row.language)
        return StoryState(available=title is not None, title=title)
    story = await repository.story(db, user_id, story_id)
    if story is None or story.status != "accepted" or as_utc(story.expires_at) <= now:
        return StoryState(available=False, generated=True)
    return StoryState(available=True, title=story.title, generated=True)


# --- Views ---------------------------------------------------------------------------------------

def progress(s: engine.Snapshot) -> dict:
    """The parts of `state` a page shows: never the encouragement bookkeeping."""
    return {key: value for key, value in s.state.items() if key not in ("said", "recent")}


def encouragement_of(row: RelaxSession, profile: User | None) -> Encouragement | None:
    said = row.state.get("said")
    if not said or not row.config.get("encouragement") or not companion_ok(row.companion, profile):
        return None
    address = profile.hindi_address if profile else None
    words = encouragement.text(said["line"], row.language, address)
    if words is None:
        return None
    return Encouragement(line=said["line"], moment=said["moment"], seq=said.get("seq", 1), text=words,
                         companion=row.companion)


async def view(db: AsyncSession, user_id: str, row: RelaxSession, profile: User | None,
               now: datetime | None = None) -> SessionOut:
    now = now or utcnow()
    s = snapshot(row)
    return SessionOut(
        id=row.id, activity=row.activity, environment=row.environment, companion=row.companion,
        language=row.language, status=row.status, finished=row.finished, config=row.config, progress=progress(s),
        phase_ms=row.phase_ms, elapsed_ms=engine.elapsed(s, now), remaining_ms=engine.remaining(s, now),
        version=row.version, started_at=s.started_at, completed_at=s.completed_at,
        created_at=as_utc(row.created_at), updated_at=as_utc(row.updated_at),
        encouragement=encouragement_of(row, profile), story=await story_state(db, user_id, row, now),
        companion_available=row.companion is None or companion_ok(row.companion, profile))


def discarded_view(row: RelaxSession, now: datetime) -> SessionOut:
    return SessionOut(id=row.id, activity=row.activity, environment=row.environment, companion=row.companion,
                      language=row.language, status=engine.DISCARDED, finished=None, config=row.config, progress={},
                      phase_ms=row.phase_ms, elapsed_ms=0, remaining_ms=row.phase_ms, version=row.version,
                      started_at=None, completed_at=None, created_at=as_utc(row.created_at), updated_at=now)


# --- Loading and saving --------------------------------------------------------------------------

async def owned(db: AsyncSession, user_id: str, session_id: str) -> RelaxSession:
    row = await repository.get(db, user_id, session_id)
    if row is None:
        raise NotFoundError("This session doesn't exist or has been deleted.", code="session_not_found")
    return row


async def refreshed(db: AsyncSession, user_id: str, row: RelaxSession, profile: User | None,
                    now: datetime) -> RelaxSession | None:
    """The row brought up to `now` and saved if that changed it. None if it was closed before it started."""
    result = engine.reconcile(snapshot(row), now, idle_after())
    if not result.changed:
        return row
    # Read before the try: a rollback expires `row`, and loading it again from there isn't allowed in async.
    row_id = row.id
    try:
        if result.snapshot.status == engine.DISCARDED:
            await repository.delete_session(db, user_id, row_id)
            await db.commit()
            return None
        speak(result.snapshot, row.companion, profile, result.moments, f"{row_id}:{row.version}")
        store(row, result.snapshot, now)
        await db.commit()
    except (StaleDataError, IntegrityError):
        # Another tab saved first; its version is the one to show.
        await db.rollback()
        fresh = await repository.get(db, user_id, row_id)
        return fresh
    return row


async def conflict(db: AsyncSession, user_id: str, session_id: str, profile: User | None,
                   detail: str = "This session changed in another tab. Here is the latest.") -> SessionConflict:
    await db.rollback()
    latest = await owned(db, user_id, session_id)
    return SessionConflict(detail, "version_conflict", await view(db, user_id, latest, profile))


async def open_conflict(db: AsyncSession, user_id: str, row: RelaxSession, profile: User | None) -> SessionConflict:
    return SessionConflict("Another Relax Together session is still open. Resume it or end it first.",
                           "session_open", await view(db, user_id, row, profile))


# --- Operations ----------------------------------------------------------------------------------

async def create(db: AsyncSession, user_id: str, body: SessionCreate) -> SessionOut:
    now = utcnow()
    profile = await db.get(User, user_id)
    if existing := await repository.by_request(db, user_id, body.request_id):
        row = await refreshed(db, user_id, existing, profile, now)
        if row is None:
            raise NotFoundError("This session was closed before it started.", code="session_not_found")
        return await view(db, user_id, row, profile, now)
    config = activities.validate(body.activity, body.config)
    if body.companion:
        eligibility.ensure_eligible(eligibility.find_character(body.companion), profile)
    await check_content(db, user_id, body.activity, config, body.language, now)
    if (other := await repository.open_session(db, user_id)) and (
            other := await refreshed(db, user_id, other, profile, now)) and other.status in engine.OPEN:
        raise await open_conflict(db, user_id, other, profile)

    s, moments = engine.new(body.activity, config), []
    if body.start:
        result = engine.apply(s, "start", now)
        s, moments = result.snapshot, result.moments
    row = RelaxSession(id=str(uuid4()), user_id=user_id, activity=body.activity, environment=body.environment,
                       companion=body.companion, language=body.language, request_id=body.request_id, created_at=now)
    speak(s, body.companion, profile, moments, f"{row.id}:0")
    store(row, s, now)
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        # A repeated request, or another tab opening a session at the same moment.
        await db.rollback()
        if existing := await repository.by_request(db, user_id, body.request_id):
            return await view(db, user_id, existing, profile, now)
        if other := await repository.open_session(db, user_id):
            raise await open_conflict(db, user_id, other, profile) from None
        raise
    log_event(logger, "relax_session_created", activity=body.activity, companion=bool(body.companion))
    return await view(db, user_id, row, profile, now)


async def current(db: AsyncSession, user_id: str) -> SessionOut | None:
    now = utcnow()
    row = await repository.open_session(db, user_id)
    if row is None:
        return None
    profile = await db.get(User, user_id)
    row = await refreshed(db, user_id, row, profile, now)
    if row is None or row.status not in engine.OPEN:
        return None
    return await view(db, user_id, row, profile, now)


async def read(db: AsyncSession, user_id: str, session_id: str) -> SessionOut:
    now = utcnow()
    profile = await db.get(User, user_id)
    row = await refreshed(db, user_id, await owned(db, user_id, session_id), profile, now)
    if row is None:
        raise NotFoundError("This session was closed before it started.", code="session_not_found")
    return await view(db, user_id, row, profile, now)


async def act(db: AsyncSession, user_id: str, session_id: str, body: ActionIn) -> SessionOut:
    now = utcnow()
    profile = await db.get(User, user_id)
    row = await owned(db, user_id, session_id)
    reconciled = engine.reconcile(snapshot(row), now, idle_after())
    if reconciled.snapshot.status == engine.DISCARDED:
        await repository.delete_session(db, user_id, row.id)
        await db.commit()
        raise NotFoundError("This session was closed before it started.", code="session_not_found")
    try:
        result = engine.apply(reconciled.snapshot, body.type, now)
    except engine.NotAllowed:
        if reconciled.changed:
            await refreshed(db, user_id, row, profile, now)
        raise
    if result.changed and body.version != row.version:
        if reconciled.changed:
            await refreshed(db, user_id, row, profile, now)
        raise await conflict(db, user_id, row.id, profile)
    final = result if result.changed else reconciled
    if not final.changed:
        return await view(db, user_id, row, profile, now)
    try:
        if final.snapshot.status == engine.DISCARDED:
            await repository.delete_session(db, user_id, row.id)
            await db.commit()
            return discarded_view(row, now)
        speak(final.snapshot, row.companion, profile, reconciled.moments + result.moments, f"{row.id}:{row.version}")
        store(row, final.snapshot, now)
        await db.commit()
    except (StaleDataError, IntegrityError):
        raise await conflict(db, user_id, session_id, profile) from None
    return await view(db, user_id, row, profile, now)


async def patch(db: AsyncSession, user_id: str, session_id: str, body: SessionPatch) -> SessionOut:
    """Scene, sound, language, story bookmark or relaxation step. Never touches the timer."""
    now = utcnow()
    profile = await db.get(User, user_id)
    row = await refreshed(db, user_id, await owned(db, user_id, session_id), profile, now)
    if row is None:
        raise NotFoundError("This session was closed before it started.", code="session_not_found")
    if row.status in engine.FINAL:
        raise engine.NotAllowed("This session has finished. Start a new one instead.", code="session_finished")
    if body.version != row.version:
        raise await conflict(db, user_id, row.id, profile)
    config, state = dict(row.config), dict(row.state)
    if body.sound is not None:
        if row.activity not in ("ambient", "focus", "study"):
            raise AppError("This activity has no sound setting.", code="invalid_settings", status_code=422)
        config = activities.validate(row.activity, {**config, "sound": body.sound})
    if body.language is not None and body.language != row.language:
        if row.activity not in ("story", "relaxation", "gratitude"):
            raise AppError("This activity's language can't change once it has begun.", code="invalid_settings",
                           status_code=422)
        await check_content(db, user_id, row.activity, config, body.language, now)
        row.language = body.language
    if body.bookmark is not None:
        if row.activity != "story":
            raise AppError("Only stories have bookmarks.", code="invalid_settings", status_code=422)
        curated = content.stories().get(config["story"])
        stored = None if curated else await repository.story(db, user_id, config["story"])
        length = len(curated.paragraphs.get(row.language, ())) if curated else len((stored and stored.paragraphs) or [])
        state["bookmark"] = min(body.bookmark, max(0, length - 1))
    if body.step is not None:
        if row.activity != "relaxation":
            raise AppError("Only guided relaxation has steps.", code="invalid_settings", status_code=422)
        state["step"] = min(body.step, len(content.scripts()[config["script"]].steps) - 1)
    if body.environment is not None:
        row.environment = body.environment
    row.config, row.state, row.updated_at = config, state, now
    try:
        await db.commit()
    except StaleDataError:
        raise await conflict(db, user_id, session_id, profile) from None
    return await view(db, user_id, row, profile, now)


async def encourage(db: AsyncSession, user_id: str, session_id: str, version: int) -> SessionOut:
    """A line from the companion's local bank, on request. No model is asked."""
    now = utcnow()
    profile = await db.get(User, user_id)
    row = await refreshed(db, user_id, await owned(db, user_id, session_id), profile, now)
    if row is None or row.status not in engine.OPEN:
        raise engine.NotAllowed("This session has finished.", code="session_finished")
    if not row.companion or not companion_ok(row.companion, profile):
        raise engine.NotAllowed("This session has no companion.", code="no_companion")
    if not row.config.get("encouragement"):
        raise engine.NotAllowed("Encouragement is turned off for this session.", code="encouragement_off")
    if version != row.version:
        raise await conflict(db, user_id, row.id, profile)
    s = snapshot(row)
    speak(s, row.companion, profile, ["requested"], f"{row.id}:{row.version}:asked")
    row.state, row.updated_at = dict(s.state), now
    try:
        await db.commit()
    except StaleDataError:
        raise await conflict(db, user_id, session_id, profile) from None
    return await view(db, user_id, row, profile, now)


# --- Talking with the companion --------------------------------------------------------------------

# Where the user writes to the companion: Quiet Conversation, and a gratitude reflection they chose to share.
TALKS = ("quiet", "gratitude")
WORDS_CUE = "(The user pressed a button asking for a few words of encouragement during this activity.)"


def setting_for(row: RelaxSession, words: bool) -> str:
    """How the companion is told where it is: fixed server text, never anything the user wrote."""
    name = {"breathing": "guided breathing", "story": "a bedtime story", "ambient": "ambient sounds",
            "relaxation": "guided relaxation", "gratitude": "a gratitude reflection", "quiet": "a quiet conversation",
            "focus": "a focus session", "study": "a study session with timed rounds and breaks"}[row.activity]
    if words:
        return (f"The user is in {name} and asked for a few words of encouragement. Offer one or two short, "
                "kind sentences that fit the activity. Don't ask them to keep going or to do more.")
    if row.activity == "gratitude":
        return ("The user is writing a gratitude reflection and chose to share it with you. Respond warmly to what "
                "they shared, without judging, analysing or adding to it.")
    return "A quiet conversation: the user may talk, or simply sit with you for a while."


async def conversation(db: AsyncSession, user_id: str, session_id: str, *, words: bool) -> tuple[RelaxSession, User | None, str]:
    """The open session, its profile and setting, once the companion may still be asked. Nothing about the
    conversation is stored: the reply comes from the temporary chat pipeline and lives only in the browser."""
    now = utcnow()
    profile = await db.get(User, user_id)
    row = await refreshed(db, user_id, await owned(db, user_id, session_id), profile, now)
    if row is None or row.status not in engine.OPEN:
        raise engine.NotAllowed("This session has finished.", code="session_finished")
    if not row.companion:
        raise engine.NotAllowed("This session has no companion.", code="no_companion")
    eligibility.ensure_eligible(eligibility.find_character(row.companion), profile)
    if words and not row.config.get("encouragement"):
        raise engine.NotAllowed("Encouragement is turned off for this session.", code="encouragement_off")
    if not words and row.activity not in TALKS:
        raise engine.NotAllowed("Talking with a companion is part of Quiet Conversation.", code="no_conversation")
    await db.commit()               # no transaction stays open while the companion answers
    return row, profile, setting_for(row, words)


def summary(row: RelaxSession, now: datetime) -> SessionSummary:
    s = snapshot(row)
    study = row.activity == "study"
    focus = totals_focus(s, now)
    return SessionSummary(
        id=row.id, activity=row.activity, environment=row.environment, companion=row.companion,
        language=row.language, status=row.status, finished=row.finished, duration_ms=engine.duration(s, now),
        focus_ms=focus, rounds=row.state.get("completed_rounds") if study else None,
        away_rounds=row.state.get("away_rounds") if study else None, started_at=s.started_at,
        completed_at=s.completed_at)


def totals_focus(s: engine.Snapshot, now: datetime) -> int | None:
    if s.activity == "study":
        return engine.totals(s, now)[0]
    if s.activity == "focus":
        return engine.elapsed(s, now)
    return None


async def history(db: AsyncSession, user_id: str, params: PageParams) -> Page[SessionSummary]:
    now = utcnow()
    rows, cursor = await repository.history(db, user_id, params)
    return Page(items=[summary(row, now) for row in rows], next_cursor=cursor)


async def stats(db: AsyncSession, user_id: str) -> StatsOut:
    """Counts and timer time from stored records only. Timer time is not proof of attention."""
    now = utcnow()
    since = now - timedelta(days=settings.relax_history_days)
    rows = await repository.finished_since(db, user_id, since)
    counts: dict[str, int] = {}
    focus = relaxing = 0
    for row in rows:
        s = snapshot(row)
        counts[row.activity] = counts.get(row.activity, 0) + 1
        focus += totals_focus(s, now) or 0
        if row.activity in RELAXING:
            relaxing += engine.duration(s, now) or 0
    return StatsOut(
        completed=sum(1 for row in rows if row.status == engine.COMPLETED),
        ended_early=sum(1 for row in rows if row.status == engine.ENDED), focus_ms=focus, relaxation_ms=relaxing,
        by_activity=[ActivityCount(activity=key, sessions=counts[key]) for key in activities.ACTIVITIES if key in counts],
        since=since, retention_days=settings.relax_history_days)


async def delete(db: AsyncSession, user_id: str, session_id: str) -> None:
    if not await repository.delete_session(db, user_id, session_id):
        raise NotFoundError("This session doesn't exist or has been deleted.", code="session_not_found")
    await db.commit()


async def delete_history(db: AsyncSession, user_id: str) -> int:
    removed = await repository.delete_history(db, user_id)
    await db.commit()
    return removed


async def prune_expired(db: AsyncSession) -> tuple[int, int]:
    """Startup clean-up: finished records past the retention period and expired generated stories."""
    now = utcnow()
    sessions = await repository.delete_finished_before(db, now - timedelta(days=settings.relax_history_days))
    stories = await repository.delete_expired_stories(db, now, now - timedelta(minutes=10))
    await db.commit()
    if sessions or stories:
        log_event(logger, "relax_pruned", sessions=sessions, stories=stories)
    return sessions, stories
