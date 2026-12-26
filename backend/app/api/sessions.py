"""Recent confirmation by email code, and the account's sign-in sessions (S11, S12).

Codes go to the email the account already signs in with, through the same Supabase project, and never
create a provider account. A confirmation is kept on the session that asked for it, for one purpose, for at
most ten minutes by the server's clock. Listing sessions needs only the session; ending other sessions, or
all of them, needs a confirmation for "sessions".
"""
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, ValidationError

from app.api import auth
from app.api.auth import SignedInAccount
from app.api.deps import AccountWriteLimit, DbSession
from app.core.limits import enforce, limit_by_ip
from app.db.models import utcnow
from app.repositories import sessions as repository
from app.services import sessions as service

router = APIRouter(prefix="/auth", tags=["authentication"], dependencies=[AccountWriteLimit])


class RecentRequest(BaseModel):
    purpose: service.Purpose


class RecentVerify(RecentRequest):
    code: str = Field(pattern=r"^[0-9]{6,10}$")


class RecentGrant(BaseModel):
    purpose: service.Purpose
    valid_for: int


class SessionOut(BaseModel):
    id: str
    current: bool
    client: str | None
    created_at: datetime | None
    last_seen_at: datetime | None
    expires_at: datetime


class SessionList(BaseModel):
    sessions: list[SessionOut]


def provider_user(account) -> str:
    provider_id = service.provider_user_id(account.id)
    if provider_id is None:
        raise HTTPException(409, "Confirming by email isn’t available for this account.")
    return provider_id


def session_hash(request: Request) -> str:
    # Set by `current_account` for the session it accepted.
    token_hash = getattr(request.state, "session_hash", None)
    if not token_hash:
        raise HTTPException(401, "Sign in to continue.")
    return token_hash


@router.post("/recent/request", dependencies=[limit_by_ip("otp_ip")])
async def request_recent(body: RecentRequest, account: SignedInAccount) -> dict:
    provider_user(account)
    enforce("recent_auth_account", account.id)
    enforce("otp_email", account.email.lower())
    await auth.supabase_auth("otp", {"email": account.email.lower(), "create_user": False})
    return {"ok": True}


@router.post("/recent/verify", dependencies=[limit_by_ip("verify_ip")])
async def verify_recent(body: RecentVerify, account: SignedInAccount, request: Request, db: DbSession) -> RecentGrant:
    provider_id = provider_user(account)
    enforce("recent_verify_account", account.id)
    enforce("verify_email", account.email.lower())
    token_hash = session_hash(request)
    upstream = await auth.supabase_auth("verify", {"email": account.email.lower(), "token": body.code, "type": "email"})
    try:
        verified = auth.VerificationResponse.model_validate_json(upstream.content).user
    except ValidationError:
        raise HTTPException(503, "Email sign-in is temporarily unavailable. Try again shortly.") from None
    # The code must belong to this account's own provider user, not merely to the same address.
    if str(verified.id) != provider_id or verified.email.lower() != account.email.lower():
        raise HTTPException(400, "That code could not be verified for this account.")
    if not await repository.grant(db, token_hash, account.id, body.purpose, utcnow()):
        raise HTTPException(401, "Sign in to continue.")
    await db.commit()
    return RecentGrant(purpose=body.purpose, valid_for=int(service.recent_window().total_seconds()))


@router.get("/sessions")
async def list_sessions(account: SignedInAccount, request: Request, db: DbSession) -> SessionList:
    views = await service.list_sessions(db, account.id, session_hash(request))
    return SessionList(sessions=[SessionOut(**view.__dict__) for view in views])


@router.delete("/sessions/{handle}")
async def revoke_session(handle: str, account: SignedInAccount, request: Request, db: DbSession) -> dict:
    current = session_hash(request)
    await service.require_recent(db, current, account.id, "sessions")
    await service.revoke_session(db, account.id, current, handle)
    await db.commit()
    return {"ok": True}


@router.post("/sessions/revoke-others")
async def revoke_others(account: SignedInAccount, request: Request, db: DbSession) -> dict:
    current = session_hash(request)
    await service.require_recent(db, current, account.id, "sessions")
    revoked = await repository.revoke_all(db, account.id, keep=current)
    await db.commit()
    return {"revoked": revoked}


@router.post("/logout-all")
async def logout_all(account: SignedInAccount, request: Request, response: Response, db: DbSession) -> dict:
    await service.require_recent(db, session_hash(request), account.id, "sessions")
    revoked = await repository.revoke_all(db, account.id)
    await db.commit()
    response.delete_cookie(auth.cookie_name(), path="/", secure=auth.settings.auth_cookie_secure,
                           httponly=True, samesite="lax")
    return {"revoked": revoked}
