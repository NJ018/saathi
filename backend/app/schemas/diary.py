"""My Diary's cloud journal: request and response shapes.

Writing is stored exactly as sent: no field is trimmed, normalised or cut. A value that is too long is
refused with a message naming the field and never echoing it (see app.core.errors). Search terms travel
in a POST body so they never reach a URL or the access log.
"""
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import settings
from app.schemas.chat import HISTORY_ITEMS, HistoryTurn

CLIENT_ID_PATTERN = r"^[\x21-\x7e]{1,64}$"     # the device's entry ID: printable ASCII, no spaces
TITLE_CHARS = 120
TAGS_PER_ENTRY = 10
TAG_CHARS = 24
MOOD_CHARS = 32


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


Tag = Annotated[str, Field(min_length=1, max_length=TAG_CHARS)]


class EntryFields(Strict):
    """An entry's writing and details. `body` is checked against the configured limit by the service."""

    title: str = Field(default="", max_length=TITLE_CHARS)
    body: str = Field(min_length=1)
    day: date
    mood: str = Field(default="", max_length=MOOD_CHARS)
    tags: list[Tag] = Field(default_factory=list, max_length=TAGS_PER_ENTRY)


class EntryCreate(EntryFields):
    client_id: str = Field(pattern=CLIENT_ID_PATTERN)
    created_ms: int | None = Field(default=None, ge=0)   # when the device first saved it, kept if plausible


class EntryCreateIn(EntryCreate):
    generation: int = Field(ge=1)


class EntryUpdate(Strict):
    """Only the fields that changed. `version` is the one the device last saw."""

    version: int = Field(ge=1)
    generation: int = Field(ge=1)
    title: str | None = Field(default=None, max_length=TITLE_CHARS)
    body: str | None = Field(default=None, min_length=1)
    day: date | None = None
    mood: str | None = Field(default=None, max_length=MOOD_CHARS)
    tags: list[Tag] | None = Field(default=None, max_length=TAGS_PER_ENTRY)


class EntryOut(BaseModel):
    id: str
    client_id: str
    title: str
    body: str
    day: date
    mood: str
    tags: list[str]
    version: int
    bytes: int
    created_at: datetime
    updated_at: datetime


class Limits(BaseModel):
    body_chars: int
    entries: int
    bytes: int
    import_batch: int
    marker_days: int
    discuss_chars: int


class SettingsOut(BaseModel):
    available: bool          # the deployment offers the cloud journal
    enabled: bool            # this account turned it on
    generation: int
    entry_count: int
    content_bytes: int
    consented_at: datetime | None
    limits: Limits


class SettingsIn(Strict):
    enabled: bool
    consent: bool = False    # must be true to turn the cloud journal on


class SearchIn(Strict):
    query: str = Field(default="", max_length=200)
    mood: str = Field(default="", max_length=MOOD_CHARS)
    tags: list[Tag] = Field(default_factory=list, max_length=TAGS_PER_ENTRY)
    from_day: date | None = None
    to_day: date | None = None
    limit: int = Field(default=20, ge=1, le=100)
    cursor: str | None = Field(default=None, max_length=512)


class CalendarOut(BaseModel):
    month: str
    days: dict[str, int]


class Removed(BaseModel):
    deleted: int
    generation: int


class ImportIn(Strict):
    """Entries the user chose to save to the cloud journal. Each is checked on its own, so one that can't
    be saved is reported without stopping the rest. `revive` lists entries the user chose to save again
    after they were deleted from the cloud journal."""

    generation: int = Field(ge=1)
    entries: list[dict] = Field(min_length=1)
    revive: list[str] = Field(default_factory=list)


class ImportResult(BaseModel):
    client_id: str | None
    status: str              # imported, skipped, conflict, deleted, unsupported or failed
    code: str | None = None
    field: str | None = None
    entry: EntryOut | None = None


class ImportOut(BaseModel):
    results: list[ImportResult]
    settings: SettingsOut


class DiscussIn(Strict):
    """A conversation about an excerpt the user chose and confirmed. The excerpt is the only diary text
    sent; the server never reads the journal for it."""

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
