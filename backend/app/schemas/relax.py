"""Relax Together request and response shapes. Clients send intentions (start, pause, a bookmark), never
times, owners or totals: the server works those out from its own clock and records."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.relax.activities import ACTIVITIES, ENVIRONMENTS, LANGUAGES
from app.schemas.chat import HISTORY_ITEMS, TURN_ID_PATTERN, HistoryTurn
from app.schemas.games import REQUEST_ID_PATTERN

Activity = Literal[ACTIVITIES]
Environment = Literal[ENVIRONMENTS]
Language = Literal[LANGUAGES]
Action = Literal["start", "pause", "resume", "restart", "end", "complete", "finish", "next", "skip_break"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SessionCreate(Strict):
    request_id: str = Field(pattern=REQUEST_ID_PATTERN)
    activity: Activity
    environment: Environment = "rainy-window"
    companion: str | None = Field(default=None, pattern=r"^[a-z]{2,32}$")
    language: Language = "english"
    config: dict = Field(default_factory=dict)
    start: bool = False         # create and start in one step


class ActionIn(Strict):
    type: Action
    version: int = Field(ge=1)


class VersionIn(Strict):
    version: int = Field(ge=1)


class SessionPatch(Strict):
    """Changes that never touch the timer."""

    version: int = Field(ge=1)
    environment: Environment | None = None
    language: Language | None = None
    sound: Literal["rain", "forest", "ocean", "fireplace", "wind", "brown-noise"] | None = None
    bookmark: int | None = Field(default=None, ge=0, le=200)
    step: int | None = Field(default=None, ge=0, le=100)


class Encouragement(BaseModel):
    """A line from the companion's local bank, never a model reply."""

    line: str
    moment: str
    seq: int            # goes up each time a new line is said, so a page shows each one once
    text: str
    companion: str


class StoryState(BaseModel):
    available: bool
    title: str | None = None
    generated: bool = False


class SessionOut(BaseModel):
    id: str
    activity: str
    environment: str
    companion: str | None
    language: str
    status: str
    finished: str | None
    config: dict
    progress: dict
    phase_ms: int | None
    elapsed_ms: int
    remaining_ms: int | None
    version: int
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    encouragement: Encouragement | None = None
    story: StoryState | None = None
    companion_available: bool = True


class CurrentOut(BaseModel):
    session: SessionOut | None


class SessionSummary(BaseModel):
    id: str
    activity: str
    environment: str
    companion: str | None
    language: str
    status: str
    finished: str | None
    duration_ms: int | None
    focus_ms: int | None
    rounds: int | None
    away_rounds: int | None
    started_at: datetime | None
    completed_at: datetime | None


class ActivityCount(BaseModel):
    activity: str
    sessions: int


class StatsOut(BaseModel):
    completed: int
    ended_early: int
    focus_ms: int
    relaxation_ms: int
    by_activity: list[ActivityCount]
    since: datetime
    retention_days: int


class Deleted(BaseModel):
    deleted: int


class StoryCreate(Strict):
    request_id: str = Field(pattern=REQUEST_ID_PATTERN)
    theme: str = Field(pattern=r"^[a-z-]{2,24}$")
    length: Literal["short", "medium"] = "short"
    language: Language = "english"
    companion: str | None = Field(default=None, pattern=r"^[a-z]{2,32}$")


class StorySummary(BaseModel):
    id: str
    title: str
    language: str
    languages: list[str]
    category: str
    ages: str
    minutes: int
    words: int
    generated: bool = False
    theme: str | None = None
    created_at: datetime | None = None
    expires_at: datetime | None = None


class StoryOut(StorySummary):
    paragraphs: list[str]


class GeneratedStoryOut(BaseModel):
    """The result of asking for a story. `story` is present only when it passed every check."""

    status: Literal["accepted", "rejected"]
    story: StoryOut | None = None
    detail: str | None = None
    replayed: bool = False
    alternative: StorySummary | None = None   # a curated story to read instead, when nothing is shown


class NarrationIn(Strict):
    story: str = Field(pattern=r"^[a-z0-9-]{2,40}$|^[0-9a-f-]{36}$")
    language: Language = "english"
    companion: str | None = Field(default=None, pattern=r"^[a-z]{2,32}$")


class NarrationOut(BaseModel):
    audio_b64: str
    media_type: str = "audio/mpeg"
    characters: int
    voice: str          # "companion" or "narrator"
    replayed: bool = False      # the same audio as an earlier request, with nothing spent again


class StoryLibrary(BaseModel):
    """The account's saved generated stories and its allowance. Curated titles are in the catalogue."""

    stories: list[StorySummary]
    daily_limit: int
    written_today: int
    saved_limit: int
    keep_days: int
    narration: bool = False         # a voice is configured, so reading aloud can be offered


class TalkIn(Strict):
    message: str = Field(min_length=1, max_length=2000)
    turn_id: str = Field(pattern=TURN_ID_PATTERN, min_length=8)
    history: list[HistoryTurn] = Field(default_factory=list, max_length=HISTORY_ITEMS * 2)


class TalkOut(BaseModel):
    reply: str
    crisis: bool = False
    ai_notice: str | None = None
    companion: str
    replayed: bool = False


class WordsIn(Strict):
    turn_id: str = Field(pattern=TURN_ID_PATTERN, min_length=8)
