"""Server conversation context: what JoySide AI keeps on the server for remembered chats, and deleting it
(docs/SETTINGS_PRIVACY.md#conversation-generations).

Deleting removes the companion's context on the server. The browser keeps its own copy of the messages,
which Settings > History removes separately, and saved details (Memory Lane) keep their own controls.
A deleted conversation answers its next turn with `conversation_deleted` until the user chooses to start
again, which opens an empty generation. Deleting is never limited by who may chat with a companion, and
needs a recent email-code confirmation ("conversations") on this session.
"""
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, model_validator

from app.api.auth import SignedInAccount
from app.api.deps import AccountWriteLimit
from app.api.sessions import session_hash
from app.personas.registry import CHARACTERS
from app.services import conversations as service
from app.services.eligibility import find_character

router = APIRouter(prefix="/chat/conversations", tags=["chats"], dependencies=[AccountWriteLimit])


class Summary(BaseModel):
    # Remembered conversations with server context, by companion (character key, as the browser names them).
    companions: dict[str, int]
    total: int


class DeleteRequest(BaseModel):
    scope: Literal["conversation", "companion", "all"]
    persona: str | None = Field(default=None, max_length=64)
    # The ID the browser chats with; "" is the single conversation older clients kept per companion.
    conversation_id: str | None = Field(default=None, max_length=200)
    confirm: str | None = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def complete(self):
        if self.scope != "all" and not self.persona:
            raise ValueError("Say which companion's conversations to delete.")
        if self.scope == "conversation" and self.conversation_id is None:
            raise ValueError("Say which conversation to delete.")
        if self.scope == "all" and self.confirm != "delete-all":
            raise ValueError('Confirm with "delete-all" to delete every conversation\'s server context.')
        return self


class DeleteResult(BaseModel):
    deleted: int
    # Deleted conversations whose stored checkpoints are still being removed (the deletion worker retries).
    pending: int


class RestartRequest(BaseModel):
    persona: str = Field(max_length=64)
    conversation_id: str = Field(default="", max_length=200)


class RestartResult(BaseModel):
    context_generation: int


def saver_for(request: Request):
    return request.app.state.saver


@router.get("")
async def summary(account: SignedInAccount) -> Summary:
    counts = await service.summary(account.id)
    companions = {character.key: counts[character.history_key] for character in CHARACTERS.values()
                  if character.history_key in counts}
    return Summary(companions=companions, total=sum(counts.values()))


@router.post("/delete")
async def delete(body: DeleteRequest, request: Request, account: SignedInAccount) -> DeleteResult:
    await service.require_confirmation(account.id, session_hash(request))
    history_key = find_character(body.persona).history_key if body.persona and body.scope != "all" else None
    result = await service.delete(saver_for(request), account.id, history_key=history_key,
                                  conversation_id=body.conversation_id if body.scope == "conversation" else None)
    return DeleteResult(deleted=result.conversations, pending=result.pending)


@router.post("/restart")
async def restart(body: RestartRequest, account: SignedInAccount) -> RestartResult:
    generation = await service.restart(account.id, find_character(body.persona).history_key, body.conversation_id)
    return RestartResult(context_generation=generation)
