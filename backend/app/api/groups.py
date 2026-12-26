"""Group Chats: rooms of two to six companions, their conversations and saved details (docs/GROUP_CHATS.md).

Every route is for the signed-in account and answers 404 for anyone else's group. Only sending a
message calls a model; it has its own rate limit on top of the account's write limit.
"""
from typing import Annotated

from fastapi import APIRouter, File, Form, Path, Query, Response, UploadFile

from app.api.auth import SignedInAccount
from app.api.deps import AccountWriteLimit, DbSession, limit_account
from app.config import settings
from app.core.errors import AppError
from app.schemas.common import Ok
from app.schemas.groups import (ClearIn, GroupCreate, GroupOut, GroupUpdate, MembersUpdate, MemoryOut,
                                MessageIn, MessagePage, ReadIn, TurnOut)
from app.services import group_chat, groups

router = APIRouter(prefix="/groups", tags=["groups"], dependencies=[AccountWriteLimit])
GroupId = Annotated[str, Path(min_length=1, max_length=36)]
MemoryId = Annotated[str, Path(min_length=1, max_length=36)]
MESSAGE_PAGE = 50


@router.get("", response_model=list[GroupOut])
async def list_groups(account: SignedInAccount, db: DbSession, presets: bool = True):
    """The account's rooms, most recently active first. The four preset rooms are made on the first visit.

    `presets=false` (Home) lists only the rooms that already exist and creates nothing."""
    return await groups.list_groups(db, account.id, presets=presets)


@router.post("", response_model=GroupOut, status_code=201)
async def create_group(body: GroupCreate, account: SignedInAccount, db: DbSession):
    return await groups.create_group(db, account.id, body)


@router.get("/{group_id}", response_model=GroupOut)
async def read_group(group_id: GroupId, account: SignedInAccount, db: DbSession):
    return await groups.read_group(db, account.id, group_id)


@router.patch("/{group_id}", response_model=GroupOut)
async def update_group(group_id: GroupId, body: GroupUpdate, account: SignedInAccount, db: DbSession):
    return await groups.update_group(db, account.id, group_id, body)


@router.delete("/{group_id}", response_model=Ok)
async def delete_group(group_id: GroupId, account: SignedInAccount, db: DbSession):
    await groups.delete_group(db, account.id, group_id)
    return Ok()


@router.put("/{group_id}/members", response_model=GroupOut)
async def update_members(group_id: GroupId, body: MembersUpdate, account: SignedInAccount, db: DbSession):
    return await groups.update_members(db, account.id, group_id, body)


@router.put("/{group_id}/image", response_model=GroupOut)
async def set_image(group_id: GroupId, account: SignedInAccount, db: DbSession,
                    image: UploadFile = File(...), revision: int = Form(..., ge=1)):
    data = await image.read(settings.group_image_bytes + 1)
    if not data:
        raise AppError("Choose a picture to upload.", code="invalid_image", status_code=422)
    return await groups.set_image(db, account.id, group_id, data, revision)


@router.delete("/{group_id}/image", response_model=GroupOut)
async def remove_image(group_id: GroupId, account: SignedInAccount, db: DbSession,
                       revision: Annotated[int, Query(ge=1)]):
    return await groups.remove_image(db, account.id, group_id, revision)


@router.get("/{group_id}/image")
async def read_image(group_id: GroupId, account: SignedInAccount, db: DbSession):
    picture = await groups.read_image(db, account.id, group_id)
    # Only the signed-in browser may keep a copy; the URL changes with the picture's digest.
    return Response(picture.data, media_type=picture.media_type,
                    headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff",
                             "ETag": f'"{picture.digest}"'})


@router.get("/{group_id}/messages", response_model=MessagePage)
async def list_messages(group_id: GroupId, account: SignedInAccount, db: DbSession,
                        cursor: Annotated[str | None, Query(max_length=12)] = None,
                        limit: Annotated[int, Query(ge=1, le=100)] = MESSAGE_PAGE):
    """Newest messages first page, oldest first within it; `next_cursor` fetches older ones. No model call."""
    return await groups.list_messages(db, account.id, group_id, cursor, limit)


@router.post("/{group_id}/messages", response_model=TurnOut, dependencies=[limit_account("group_chat")])
async def send_message(group_id: GroupId, body: MessageIn, account: SignedInAccount):
    """The user's message and the replies to it. A turn ID already answered is replayed without a model call."""
    return await group_chat.send(account.id, group_id, body)


@router.post("/{group_id}/read", response_model=GroupOut)
async def mark_read(group_id: GroupId, body: ReadIn, account: SignedInAccount, db: DbSession):
    return await groups.mark_read(db, account.id, group_id, body.seq)


@router.post("/{group_id}/clear", response_model=GroupOut)
async def clear(group_id: GroupId, body: ClearIn, account: SignedInAccount, db: DbSession):
    return await groups.clear(db, account.id, group_id, body)


@router.get("/{group_id}/memories", response_model=list[MemoryOut])
async def list_memories(group_id: GroupId, account: SignedInAccount, db: DbSession):
    return await groups.list_memories(db, account.id, group_id)


@router.delete("/{group_id}/memories/{memory_id}", response_model=Ok)
async def delete_memory(group_id: GroupId, memory_id: MemoryId, account: SignedInAccount, db: DbSession):
    await groups.delete_memory(db, account.id, group_id, memory_id)
    return Ok()
