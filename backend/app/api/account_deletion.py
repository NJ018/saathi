"""Deleting the account (docs/SETTINGS_PRIVACY.md#account-deletion).

`GET /account/deletion` says whether this server can delete accounts. `POST /account/deletion` starts it,
after a recent single-use email-code confirmation for "delete_account" on this session and the typed
confirmation; it signs every session out. `GET /account/deletion/status` follows a deletion with the status
token the browser made before asking, sent in the `X-Saathi-Deletion-Token` header, with no session: the
account can't sign in any more. Responses are never cached (app.main); the token is never logged.
"""
from datetime import datetime

from fastapi import APIRouter, Header, Request, Response
from pydantic import BaseModel, Field

from app.api import auth
from app.api.auth import SignedInAccount
from app.api.sessions import session_hash
from app.core.limits import enforce, limit_by_ip
from app.services import account_deletion as service

router = APIRouter(prefix="/account/deletion", tags=["account"])


class Availability(BaseModel):
    available: bool
    confirmation: str = service.CONFIRMATION


class StartRequest(BaseModel):
    confirmation: str = Field(max_length=64)
    # 32 random bytes from the browser, base64url without padding. Only its SHA-256 is kept.
    status_token: str = Field(min_length=43, max_length=43, pattern=r"^[A-Za-z0-9_-]{43}$")


class StatusOut(BaseModel):
    state: str
    step: str
    requested_at: datetime
    completed_at: datetime | None = None
    available_until: datetime | None = None
    replayed: bool = False


def to_out(status: service.Status, replayed: bool = False) -> StatusOut:
    return StatusOut(state=status.state, step=status.step, requested_at=status.requested_at,
                     completed_at=status.completed_at, available_until=status.available_until, replayed=replayed)


@router.get("")
async def availability(account: SignedInAccount) -> Availability:
    return Availability(available=service.availability().available)


@router.post("", status_code=202)
async def start(body: StartRequest, account: SignedInAccount, request: Request, response: Response) -> StatusOut:
    enforce("account_deletion", account.id)
    started = await service.start(account.id, session_hash(request), body.confirmation, body.status_token)
    # Every session of the account has ended, this one included.
    response.delete_cookie(auth.cookie_name(), path="/", secure=auth.settings.auth_cookie_secure,
                           httponly=True, samesite="lax")
    return to_out(started.status, started.replayed)


@router.get("/status", dependencies=[limit_by_ip("deletion_status")])
async def status(x_saathi_deletion_token: str = Header(default="", max_length=64)) -> StatusOut:
    return to_out(await service.status(x_saathi_deletion_token))
