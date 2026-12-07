from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select

from app.api.auth import SignedInAccount
from app.db.models import SavedMemory, utcnow
from app.db.session import SessionLocal
from app.personas.registry import get_persona

router = APIRouter(prefix="/memories", tags=["memories"])


class MemoryScope(BaseModel):
    persona: str


def check_persona(persona):
    try:
        get_persona(persona)
    except KeyError:
        raise HTTPException(404, "unknown persona")


@router.get("")
async def list_memories(persona: str, account: SignedInAccount):
    check_persona(persona)
    async with SessionLocal() as db:
        await db.execute(delete(SavedMemory).where(SavedMemory.user_id == account.id, SavedMemory.expires_at <= utcnow()))
        rows = (await db.scalars(select(SavedMemory).where(
            SavedMemory.user_id == account.id, SavedMemory.persona == persona,
        ).order_by(SavedMemory.created_at.desc()))).all()
        result = [{"id": row.id, "kind": row.kind, "quote": row.content,
                   "created_at": row.created_at.isoformat()} for row in rows]
        await db.commit()
        return result


@router.delete("")
async def forget_memories(scope: MemoryScope, account: SignedInAccount):
    check_persona(scope.persona)
    async with SessionLocal() as db:
        await db.execute(delete(SavedMemory).where(SavedMemory.user_id == account.id, SavedMemory.persona == scope.persona))
        await db.commit()
    return {"ok": True}


@router.delete("/{memory_id}")
async def forget_memory(memory_id: str, scope: MemoryScope, account: SignedInAccount):
    check_persona(scope.persona)
    async with SessionLocal() as db:
        result = await db.execute(delete(SavedMemory).where(
            SavedMemory.id == memory_id, SavedMemory.user_id == account.id, SavedMemory.persona == scope.persona,
        ))
        if result.rowcount == 0:
            raise HTTPException(404, "saved detail not found")
        await db.commit()
    return {"ok": True}
