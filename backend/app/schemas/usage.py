from datetime import date, datetime

from pydantic import BaseModel


class UsageMeter(BaseModel):
    provider: str
    metric: str
    used: int
    limit: int | None
    remaining: int | None


class UsageSummary(BaseModel):
    date: date
    resets_at: datetime
    limits_enabled: bool
    meters: list[UsageMeter]
