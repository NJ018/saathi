"""Saved details: request and response shapes (docs/MEMORY_LANE.md#api-changes).

A detail's text is kept as written apart from surrounding spaces. The rules it must meet (length, no line
breaks or links, the sensitive-content filter) are checked by the service, which answers 422
`invalid_detail` with a `reason` and never echoes the text. Every response is for the signed-in account
only, and Partner companions' details need an adult profile, except to delete them.
"""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Kind = Literal["preference", "goal", "event", "style"]
KeepDays = Literal[30, 90, 365]
Persona = Annotated[str, Field(min_length=1, max_length=64)]
# Longer than a detail may be, so an over-long one gets the "length" reason instead of a generic error.
DetailText = Annotated[str, Field(max_length=1000)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MemoryScope(BaseModel):
    persona: Persona


class MemorySharing(MemoryScope):
    shared: bool


class DetailCreate(Strict):
    """A detail the user wrote. It is kept (never deleted to make room) for `keep_days` from today."""

    persona: Persona
    kind: Kind
    quote: DetailText
    shared: bool = False
    keep_days: KeepDays = 365


class DetailUpdate(Strict):
    """A change to a detail, made against the `version` the user saw. `keep_days` keeps the detail and sets
    its expiry that many days from today; editing the text or category of a captured detail keeps it too."""

    persona: Persona
    version: int = Field(ge=1)
    quote: DetailText | None = None
    kind: Kind | None = None
    shared: bool | None = None
    keep_days: KeepDays | None = None


class DetailOut(BaseModel):
    id: str
    kind: str
    quote: str
    shared: bool
    created_at: datetime
    expires_at: datetime
    version: int
    kept: bool
    origin: Literal["chat", "manual"] | None
    edited_at: datetime | None
    updated_at: datetime | None


class SharingOut(BaseModel):
    shared: bool
    version: int


class ForgetAll(Strict):
    confirm: Literal["forget-all"]


class CompanionCount(BaseModel):
    """Details kept for one companion. `persona` is the companion's key, or the stored scope when no
    current companion uses it (`known` false). `accessible` is false for a Partner companion this account
    can't open: its details can be deleted but not read."""

    persona: str
    count: int
    kept: int
    accessible: bool
    known: bool


class Limits(BaseModel):
    captured_per_companion: int
    captured_days: int
    kept_per_companion: int
    kept_per_account: int
    keep_days: list[int]
    context_items: int


class SummaryOut(BaseModel):
    paused: bool
    companions: list[CompanionCount]
    limits: Limits


class ExportDetail(DetailOut):
    persona: str
    companion: str


class ExportOut(BaseModel):
    format: Literal["saathi-saved-details"] = "saathi-saved-details"
    version: Literal[1] = 1
    exported_at: datetime
    details: list[ExportDetail]
    not_included: list[CompanionCount]


class SettingsIn(Strict):
    paused: bool


class SettingsOut(BaseModel):
    paused: bool
