"""Preferences belong to the verified JoySide AI account and stay in its application database."""
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.api.auth import SignedInAccount
from app.api.deps import AccountWriteLimit
from app.config import settings
from app.core.errors import AppError
from app.db import session as database
from app.db.models import User
from app.services import eligibility

router = APIRouter(prefix="/profile", tags=["profile"], dependencies=[AccountWriteLimit])
Language = Literal["english", "hindi", "hinglish"]
Gender = Literal["woman", "man", "nonbinary", "another"]
HindiAddress = Literal["neutral", "feminine", "masculine"]
PreferredName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50, pattern=r"^[^\x00-\x1f\x7f]+$")]


class Profile(BaseModel):
    preferred_name: str
    age: int | None
    gender: Gender | None = None
    preferred_language: Language = "english"
    hindi_address: HindiAddress = "neutral"


class ProfileUpdate(Profile):
    preferred_name: PreferredName
    age: int = Field(strict=True, ge=1, le=130)
    # The profile as the client last read it. When given, the save only happens if the stored profile still
    # matches it, so a form left open in another tab or device can't silently undo a newer change. Clients
    # that don't send it keep the old behaviour: the save replaces the profile.
    expected: Profile | None = None


def as_profile(user: User) -> Profile:
    return Profile(preferred_name=user.name, age=user.age, gender=user.gender,
                   preferred_language=user.preferred_language or "english",
                   hindi_address=user.hindi_address or "neutral")


@router.get("")
async def read_profile(account: SignedInAccount) -> Profile | None:
    async with database.SessionLocal() as db:
        user = await db.get(User, account.id)
    return None if user is None else as_profile(user)


@router.put("")
async def save_profile(body: ProfileUpdate, account: SignedInAccount) -> Profile:
    if body.age < settings.minimum_age:
        raise AppError(eligibility.minimum_age_message(), code="age_below_minimum", status_code=422)
    values = {
        "name": body.preferred_name, "age": body.age, "is_adult": body.age >= 18,
        "gender": body.gender, "preferred_language": body.preferred_language, "hindi_address": body.hindi_address,
    }
    saved = Profile(**body.model_dump(exclude={"expected"}))
    async with database.SessionLocal() as db:
        if body.expected is None:
            insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
            await db.execute(insert(User).values(id=account.id, **values)
                             .on_conflict_do_update(index_elements=[User.id], set_=values))
            await db.commit()
            return saved
        # One conditional UPDATE compares and writes atomically, on SQLite and PostgreSQL alike. Unset language
        # and address read as their defaults, as GET shows them.
        expected = body.expected
        result = await db.execute(update(User).where(
            User.id == account.id,
            User.name == expected.preferred_name,
            User.age.is_not_distinct_from(expected.age),
            User.gender.is_not_distinct_from(expected.gender),
            func.coalesce(User.preferred_language, "english") == expected.preferred_language,
            func.coalesce(User.hindi_address, "neutral") == expected.hindi_address,
        ).values(**values).execution_options(synchronize_session=False))
        if result.rowcount == 1:
            await db.commit()
            return saved
        await db.rollback()
        user = await db.get(User, account.id)
    current = None if user is None else as_profile(user).model_dump()
    raise AppError("Your profile was changed somewhere else. Review the latest version, then save again.",
                   code="profile_changed", status_code=409, extra={"current": current})
