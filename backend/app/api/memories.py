from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app.db.models import SavedMemory, utcnow
from app.db.session import SessionLocal
from app.personas.registry import get_persona

router = APIRouter(prefix="/memories", tags=["memories"])


class MemoryScope(BaseModel):
    user_id: str = Field(min_length=1)
    persona: str


def check_persona(persona):
    try:
        get_persona(persona)
    except KeyError:
        raise HTTPException(404, "unknown persona")


@router.get("")
async def list_memories(user_id: str = Query(min_length=1), persona: str = Query()):
    check_persona(persona)
    async with SessionLocal() as db:
        await db.execute(delete(SavedMemory).where(SavedMemory.user_id == user_id, SavedMemory.expires_at <= utcnow()))
        rows = (await db.scalars(select(SavedMemory).where(
            SavedMemory.user_id == user_id, SavedMemory.persona == persona,
        ).order_by(SavedMemory.created_at.desc()))).all()
        result = [{"id": row.id, "kind": row.kind, "quote": row.content,
                   "created_at": row.created_at.isoformat()} for row in rows]
        await db.commit()
        return result


@router.delete("")
async def forget_memories(scope: MemoryScope):
    check_persona(scope.persona)
    async with SessionLocal() as db:
        await db.execute(delete(SavedMemory).where(SavedMemory.user_id == scope.user_id, SavedMemory.persona == scope.persona))
        await db.commit()
    return {"ok": True}


@router.delete("/{memory_id}")
async def forget_memory(memory_id: str, scope: MemoryScope):
    check_persona(scope.persona)
    async with SessionLocal() as db:
        result = await db.execute(delete(SavedMemory).where(
            SavedMemory.id == memory_id, SavedMemory.user_id == scope.user_id, SavedMemory.persona == scope.persona,
        ))
        if result.rowcount == 0:
            raise HTTPException(404, "saved detail not found")
        await db.commit()
    return {"ok": True}
