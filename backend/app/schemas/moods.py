"""Mood Insights' cloud mood history: request and response shapes (docs/MOOD_INSIGHTS.md).

Notes are stored exactly as sent: never trimmed, normalised or cut. A value that breaks a rule is refused
with a message naming the field and never echoing it. Listing, summary and calendar responses carry no
note text; a check-in's note is returned only when that one check-in is asked for, and by export.
"""
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import settings
from app.schemas.chat import HISTORY_ITEMS, HistoryTurn

CLIENT_ID_PATTERN = r"^[\x21-\x7e]{1,64}$"     # the device's check-in ID: printable ASCII, no spaces
MOOD_CHARS = 32
ZONE_CHARS = 64
# The mood catalogue (frontend/src/lib/moods.js), in its order. Home offers the first five.
MOODS = ("low", "tense", "okay", "good", "great", "happy", "calm", "sad", "anxious", "frustrated")
QUICK_MOODS = MOODS[:5]
Source = Literal["home", "mood-insights", "legacy-home"]
QUICK_SOURCES = ("home", "legacy-home")
Intensity = Annotated[int, Field(ge=1, le=5)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CheckinCreate(Strict):
    """A check-in as the device made it. `day` is the local date where it was made; `recorded_at` and
    `time_zone` are null only for one imported from Home's old storage."""

    client_id: str = Field(pattern=CLIENT_ID_PATTERN)
    mood: str = Field(min_length=1, max_length=MOOD_CHARS)
    intensity: Intensity | None = None
    note: str = ""
    day: date
    recorded_at: datetime | None = None
    time_zone: str | None = Field(default=None, min_length=1, max_length=ZONE_CHARS)
    source: Source
    created_ms: int | None = Field(default=None, ge=0)   # when the device first saved it, kept if plausible


class CheckinCreateIn(CheckinCreate):
    generation: int = Field(ge=1)


class CheckinUpdate(Strict):
    """Only the fields that changed. `version` is the one the device last saw. `intensity: null` removes the
    intensity. `recorded_at` with `time_zone` is for Home only: the mood was chosen again at that moment,
    on the same day. A check-in's date and source never change."""

    version: int = Field(ge=1)
    generation: int = Field(ge=1)
    mood: str | None = Field(default=None, min_length=1, max_length=MOOD_CHARS)
    intensity: Intensity | None = None
    note: str | None = None
    recorded_at: datetime | None = None
    time_zone: str | None = Field(default=None, min_length=1, max_length=ZONE_CHARS)


class CheckinOut(BaseModel):
    id: str
    client_id: str
    mood: str
    intensity: int | None
    note: str
    has_note: bool
    day: date
    recorded_at: datetime | None
    time_zone: str | None
    source: str
    version: int
    note_bytes: int
    created_at: datetime
    updated_at: datetime


class CheckinListed(BaseModel):
    """A check-in in a list: everything but its note."""

    id: str
    client_id: str
    mood: str
    intensity: int | None
    has_note: bool
    day: date
    recorded_at: datetime | None
    time_zone: str | None
    source: str
    version: int
    created_at: datetime
    updated_at: datetime


class CheckinPage(BaseModel):
    items: list[CheckinListed]
    next_cursor: str | None


class Limits(BaseModel):
    note_chars: int
    checkins: int
    note_bytes: int
    import_batch: int
    marker_days: int
    discuss_chars: int
    range_days: int
    page: int


class SettingsOut(BaseModel):
    available: bool          # the deployment offers the cloud mood history
    enabled: bool            # this account turned it on
    generation: int
    checkin_count: int
    note_bytes: int
    consented_at: datetime | None
    limits: Limits


class SettingsIn(Strict):
    enabled: bool
    consent: bool = False    # must be true to turn the cloud mood history on


class MoodCount(BaseModel):
    mood: str
    count: int
    with_intensity: int
    average_intensity: float | None   # only from at least 3 values, rounded to one decimal


class SummaryOut(BaseModel):
    from_day: date
    to_day: date
    checkins: int
    days: int
    with_intensity: int
    moods: list[MoodCount]


class CalendarDay(BaseModel):
    mood: str                # the day's latest check-in
    count: int
    moods: list[str]         # every mood that day, in catalogue order


class CalendarOut(BaseModel):
    month: str
    days: dict[str, CalendarDay]


class Removed(BaseModel):
    deleted: int
    generation: int


class ImportIn(Strict):
    """Check-ins the user chose to save to the cloud. Each is checked on its own, so one that can't be
    saved is reported without stopping the rest. `revive` lists check-ins the user chose to save again
    after they were deleted from the cloud."""

    generation: int = Field(ge=1)
    checkins: list[dict] = Field(min_length=1)
    revive: list[str] = Field(default_factory=list)


class ImportResult(BaseModel):
    client_id: str | None
    status: str              # imported, skipped, conflict, deleted, unsupported or failed
    code: str | None = None
    field: str | None = None
    checkin: CheckinOut | None = None


class ImportOut(BaseModel):
    results: list[ImportResult]
    settings: SettingsOut


class DiscussIn(Strict):
    """A conversation about a check-in. `excerpt` is exactly what the user chose to share and saw before
    sending: the mood, and the date, intensity or part of the note if they chose them. The server never
    reads their check-ins, notes or diary for it, and treats the excerpt as quoted data."""

    companion: str = Field(pattern=r"^[a-z]{2,32}$")
    excerpt: str = Field(min_length=1)
    message: str = Field(min_length=1)
    turn_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")     # required here: retries reuse it
    history: list[HistoryTurn] = Field(default_factory=list, max_length=HISTORY_ITEMS)

    @field_validator("excerpt", "message")
    @classmethod
    def written(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Write something before sending.")
        return value

    @field_validator("message")
    @classmethod
    def bounded_message(cls, value: str) -> str:
        if len(value) > settings.max_message_chars:
            raise ValueError(f"Messages can be up to {settings.max_message_chars:,} characters.")
        return value


class DiscussOut(BaseModel):
    reply: str
    crisis: bool
    ai_notice: str | None = None
    companion: str
