"""The eight Relax Together activities, their settings and their limits.

Settings are validated here, before a session exists, and stored as given in `relax_sessions.config`.
Story, script and prompt IDs are checked against the content catalogue by the service, which also knows
which generated stories belong to the account.
"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.core.errors import AppError

ENVIRONMENTS = ("rainy-window", "peaceful-garden", "cozy-cafe", "mountain-sunset", "moonlit-sky")
SOUNDS = ("rain", "forest", "ocean", "fireplace", "wind", "brown-noise")
LANGUAGES = ("english", "hinglish", "hindi")
TIMED = {"breathing", "relaxation", "focus", "study"}      # always have a timer
OPTIONAL_TIMER = {"ambient", "quiet"}                       # a timer only if minutes are chosen
SELF_PACED = {"story", "gratitude"}

ContentId = Annotated[str, Field(pattern=r"^[a-z0-9-]{2,40}$")]
StoryId = Annotated[str, Field(pattern=r"^[a-z0-9-]{2,40}$|^[0-9a-f-]{36}$")]
Sound = Literal["rain", "forest", "ocean", "fireplace", "wind", "brown-noise"]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Companion lines at the start, a break and the end. Off means none at all, not even when asked.
    encouragement: bool = True


class Breathing(Settings):
    minutes: int = Field(5, ge=1, le=30)
    inhale: int = Field(4, ge=3, le=8)
    exhale: int = Field(6, ge=4, le=10)

    @model_validator(mode="after")
    def comfortable(self):
        if self.exhale < self.inhale:
            raise ValueError("breathing out should take at least as long as breathing in")
        return self


class Relaxation(Settings):
    script: ContentId
    minutes: Literal[3, 5, 10] = 5


class Story(Settings):
    story: StoryId


class Ambient(Settings):
    sound: Sound = "rain"
    minutes: int | None = Field(None, ge=5, le=180)


class Gratitude(Settings):
    prompt: ContentId | None = None


class Quiet(Settings):
    minutes: int | None = Field(None, ge=5, le=120)


class Focus(Settings):
    minutes: int = Field(25, ge=5, le=120)
    sound: Sound | None = None


class Study(Settings):
    work: int = Field(25, ge=10, le=60)
    short_break: int = Field(5, ge=3, le=15)
    long_break: int = Field(15, ge=0, le=30)        # 0: no long break after the last round
    rounds: int = Field(4, ge=1, le=8)
    chime: bool = True
    sound: Sound | None = None

    @model_validator(mode="after")
    def long_break_length(self):
        if 0 < self.long_break < 10:
            raise ValueError("a long break lasts 10 to 30 minutes, or 0 for none")
        return self


SETTINGS: dict[str, type[Settings]] = {
    "breathing": Breathing, "story": Story, "ambient": Ambient, "relaxation": Relaxation,
    "gratitude": Gratitude, "quiet": Quiet, "focus": Focus, "study": Study,
}
ACTIVITIES = tuple(SETTINGS)


def validate(activity: str, config: dict) -> dict:
    """The activity's settings with defaults filled in, or a 422 naming what's wrong."""
    try:
        return SETTINGS[activity].model_validate(config).model_dump()
    except ValidationError as error:
        problem = error.errors()[0]
        where = ".".join(str(part) for part in problem["loc"]) or "config"
        raise AppError(f"{where}: {problem['msg']}", code="invalid_settings", status_code=422) from None


def phase_length(activity: str, config: dict) -> int | None:
    """Milliseconds the first timed phase lasts, or None when the activity has no timer."""
    minutes = config.get("work") if activity == "study" else config.get("minutes")
    return None if activity in SELF_PACED or minutes is None else minutes * 60_000


def first_state(activity: str) -> dict:
    if activity == "study":
        return {"phase": "focus", "round": 1, "completed_rounds": 0, "away_rounds": 0,
                "focus_ms": 0, "break_ms": 0, "next": None}
    if activity == "story":
        return {"bookmark": 0}
    if activity == "relaxation":
        return {"step": 0}
    return {}
