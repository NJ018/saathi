from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select, update

from app.api.auth import SignedInAccount
from app.api.deps import AccountWriteLimit
from app.db.models import SavedMemory, User, utcnow
from app.db.session import SessionLocal
from app.personas.registry import get_character
from app.services import eligibility

router = APIRouter(prefix="/memories", tags=["memories"], dependencies=[AccountWriteLimit])


class MemoryScope(BaseModel):
    persona: str


class MemorySharing(MemoryScope):
    shared: bool


def memory_scope(persona: str) -> str:
    try:
        return get_character(persona).history_key
    except KeyError:
        raise HTTPException(404, "unknown persona")


async def ensure_eligible(db, persona: str, account_id: str) -> None:
    # Reading or sharing Partner details follows the same 18+ rule as chatting.
    # Deleting is always allowed so people can remove their own data.
    eligibility.ensure_eligible(get_character(persona), await db.get(User, account_id))


@router.get("")
async def list_memories(persona: str, account: SignedInAccount):
    key = persona
    persona = memory_scope(persona)
    async with SessionLocal() as db:
        await ensure_eligible(db, key, account.id)
        await db.execute(delete(SavedMemory).where(SavedMemory.user_id == account.id, SavedMemory.expires_at <= utcnow()))
        rows = (await db.scalars(select(SavedMemory).where(
            SavedMemory.user_id == account.id, SavedMemory.persona == persona,
        ).order_by(SavedMemory.created_at.desc()))).all()
        result = [{"id": row.id, "kind": row.kind, "quote": row.content, "shared": row.is_shared,
                   "created_at": row.created_at.isoformat()} for row in rows]
        await db.commit()
        return result


@router.delete("")
async def forget_memories(scope: MemoryScope, account: SignedInAccount):
    persona = memory_scope(scope.persona)
    async with SessionLocal() as db:
        await db.execute(delete(SavedMemory).where(SavedMemory.user_id == account.id, SavedMemory.persona == persona))
        await db.commit()
    return {"ok": True}


@router.delete("/{memory_id}")
async def forget_memory(memory_id: str, scope: MemoryScope, account: SignedInAccount):
    persona = memory_scope(scope.persona)
    async with SessionLocal() as db:
        result = await db.execute(delete(SavedMemory).where(
            SavedMemory.id == memory_id, SavedMemory.user_id == account.id, SavedMemory.persona == persona,
        ))
        if result.rowcount == 0:
            raise HTTPException(404, "saved detail not found")
        await db.commit()
    return {"ok": True}


@router.put("/{memory_id}/sharing")
async def change_sharing(memory_id: str, scope: MemorySharing, account: SignedInAccount):
    persona = memory_scope(scope.persona)
    async with SessionLocal() as db:
        await ensure_eligible(db, scope.persona, account.id)
        result = await db.execute(update(SavedMemory).where(
            SavedMemory.id == memory_id, SavedMemory.user_id == account.id,
            SavedMemory.persona == persona, SavedMemory.expires_at > utcnow(),
        ).values(is_shared=scope.shared))
        if result.rowcount == 0:
            raise HTTPException(404, "saved detail not found")
        await db.commit()
    return {"shared": scope.shared}
