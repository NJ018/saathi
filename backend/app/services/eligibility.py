"""Who may use which companion.

Partner companions (adults-only category) need a saved profile with an age of
18 or older. Chat, voice, saved-detail listing and sharing all check this; deleting
saved details is always allowed so people can remove their own data.

Where MINIMUM_AGE is above 1 (18 in the production image, docs/DEPLOYMENT.md#beta-access), every companion
also needs a saved age of at least that. Settings, export and deletion never check it.
"""
from app.config import settings
from app.core.errors import AppError, NotFoundError
from app.personas.registry import CHARACTERS, Character, get_character

ADULTS_ONLY_MESSAGE = "Partner companions are available to users aged 18 and older with a saved profile."


def minimum_age_message() -> str:
  return f"JoySide AI is for people aged {settings.minimum_age} and over."


def meets_minimum_age(profile) -> bool:
  if settings.minimum_age <= 1:
    return True
  return profile is not None and profile.age is not None and profile.age >= settings.minimum_age


def is_adult(profile) -> bool:
  return profile is not None and profile.age is not None and profile.age >= 18


def find_character(key: str) -> Character:
  try:
    return get_character(key)
  except KeyError:
    raise NotFoundError("unknown persona") from None


def ensure_eligible(character: Character, profile) -> None:
  if not meets_minimum_age(profile):
    raise AppError(minimum_age_message(), code="age_below_minimum", status_code=403)
  if character.category.adults_only and not is_adult(profile):
    raise AppError(ADULTS_ONLY_MESSAGE, code="forbidden", status_code=403)


def excluded_history_keys(profile) -> tuple[str, ...]:
  """Saved-detail scopes this profile may not draw on, even when a detail is shared."""
  if is_adult(profile):
    return ()
  return tuple(sorted({character.history_key for character in CHARACTERS.values() if character.category.adults_only}))
