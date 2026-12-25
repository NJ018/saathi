"""Saved details: list, read, write, edit, share, keep, delete, export, and the account-wide pause.

Every route needs a signed-in account and touches only that account's details; another account's detail ID
answers 404. No route calls a model, and none logs a detail's text. The rules are in app.services.memories.
"""
from typing import Annotated

from fastapi import APIRouter, Path, Query, Response

from app.api.auth import SignedInAccount
from app.api.deps import AccountWriteLimit, DbSession
from app.schemas.common import Ok
from app.schemas.memories import (DetailCreate, DetailOut, DetailUpdate, ExportOut, ForgetAll, MemoryScope, MemorySharing,
                                  SettingsIn, SettingsOut, SharingOut, SummaryOut)
from app.services import memories

router = APIRouter(prefix="/memories", tags=["memories"], dependencies=[AccountWriteLimit])
MemoryId = Annotated[str, Path(min_length=1, max_length=64)]
PersonaQuery = Annotated[str, Query(min_length=1, max_length=64)]


@router.get("", response_model=list[DetailOut])
async def list_memories(persona: PersonaQuery, account: SignedInAccount, db: DbSession) -> list[DetailOut]:
    """One companion's unexpired details, newest first."""
    return await memories.list_details(db, account.id, persona)


@router.post("", response_model=DetailOut, status_code=201)
async def create_memory(body: DetailCreate, response: Response, account: SignedInAccount, db: DbSession) -> DetailOut:
    """A detail the user wrote. 201 when new, 200 when the companion already keeps the same text."""
    detail, created = await memories.create_detail(db, account.id, body)
    if not created:
        response.status_code = 200
    return detail


@router.get("/summary", response_model=SummaryOut)
async def read_summary(account: SignedInAccount, db: DbSession) -> SummaryOut:
    """Counts per companion (no text), the pause and the limits."""
    return await memories.summary(db, account.id)


@router.get("/export", response_model=ExportOut)
async def export_memories(account: SignedInAccount, db: DbSession) -> ExportOut:
    return await memories.export(db, account.id)


@router.get("/settings", response_model=SettingsOut)
async def read_settings(account: SignedInAccount, db: DbSession) -> SettingsOut:
    return await memories.read_settings(db, account.id)


@router.put("/settings", response_model=SettingsOut)
async def change_settings(body: SettingsIn, account: SignedInAccount, db: DbSession) -> SettingsOut:
    return await memories.change_settings(db, account.id, body.paused)


@router.post("/forget-all", response_model=Ok)
async def forget_everything(body: ForgetAll, account: SignedInAccount, db: DbSession) -> Ok:
    """Every saved detail of the account, Partner companions' included."""
    await memories.forget_all(db, account.id)
    return Ok()


@router.delete("", response_model=Ok)
async def forget_memories(scope: MemoryScope, account: SignedInAccount, db: DbSession) -> Ok:
    await memories.forget_companion(db, account.id, scope.persona)
    return Ok()


@router.get("/{memory_id}", response_model=DetailOut)
async def read_memory(memory_id: MemoryId, persona: PersonaQuery, account: SignedInAccount, db: DbSession) -> DetailOut:
    return await memories.read_detail(db, account.id, persona, memory_id)


@router.patch("/{memory_id}", response_model=DetailOut)
async def edit_memory(memory_id: MemoryId, body: DetailUpdate, account: SignedInAccount, db: DbSession) -> DetailOut:
    return await memories.edit_detail(db, account.id, memory_id, body)


@router.delete("/{memory_id}", response_model=Ok)
async def forget_memory(memory_id: MemoryId, scope: MemoryScope, account: SignedInAccount, db: DbSession) -> Ok:
    await memories.forget_one(db, account.id, memory_id, scope.persona)
    return Ok()


@router.put("/{memory_id}/sharing", response_model=SharingOut)
async def change_sharing(memory_id: MemoryId, scope: MemorySharing, account: SignedInAccount, db: DbSession) -> SharingOut:
    return await memories.change_sharing(db, account.id, memory_id, scope.persona, scope.shared)
