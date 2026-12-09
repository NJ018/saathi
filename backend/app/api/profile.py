"""Preferences belong to the verified Saathi account and stay in its application database."""
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.api.auth import SignedInAccount
from app.api.deps import AccountWriteLimit
from app.db import session as database
from app.db.models import User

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


@router.get("")
async def read_profile(account: SignedInAccount) -> Profile | None:
    async with database.SessionLocal() as db:
        user = await db.get(User, account.id)
    if user is None:
        return None
    return Profile(preferred_name=user.name, age=user.age, gender=user.gender,
                   preferred_language=user.preferred_language or "english",
                   hindi_address=user.hindi_address or "neutral")


@router.put("")
async def save_profile(body: ProfileUpdate, account: SignedInAccount) -> Profile:
    values = {
        "name": body.preferred_name, "age": body.age, "is_adult": body.age >= 18,
        "gender": body.gender, "preferred_language": body.preferred_language, "hindi_address": body.hindi_address,
    }
    async with database.SessionLocal() as db:
        insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
        await db.execute(insert(User).values(id=account.id, **values)
                         .on_conflict_do_update(index_elements=[User.id], set_=values))
        await db.commit()
    return body
