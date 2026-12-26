from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, HttpUrl, ValidationError
from sqlalchemy import delete, select, update

from app.config import settings
from app.core.limits import enforce, limit_by_ip
from app.core.logging import account_ref, bind_request
from app.db import session as database
from app.db.models import AuthSession, utcnow
from app.services import sessions

router = APIRouter(prefix="/auth", tags=["authentication"])


class EmailRequest(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class VerifyRequest(EmailRequest):
    code: str = Field(pattern=r"^[0-9]{6,10}$")


class VerifiedProviderUser(BaseModel):
    id: UUID
    email: str


class VerificationResponse(BaseModel):
    user: VerifiedProviderUser


class Account(BaseModel):
    id: str
    email: str


def require_site_origin(request: Request) -> None:
    # Browser writes, including multipart audio and sign-in, must originate at Saathi.
    if request.headers.get("origin") not in settings.cors_origins:
        raise HTTPException(403, "Request origin is not allowed.")


def cookie_name() -> str:
    return "__Host-saathi_session" if settings.auth_cookie_secure else "saathi_session"


def request_token_hash(request: Request) -> str | None:
    token = request.cookies.get(cookie_name(), "")
    if len(token) == 43:
        return sha256(token.encode()).hexdigest()
    return None


# A session's last use is recorded at most this often, not on every request.
LAST_SEEN_EVERY = timedelta(hours=1)


async def current_account(request: Request) -> Account:
    if request.method not in {"GET", "HEAD"}:
        require_site_origin(request)
    token_hash = request_token_hash(request)
    if token_hash:
        now = utcnow()
        async with database.SessionLocal() as db:
            session = await db.scalar(select(AuthSession).where(
                AuthSession.token_hash == token_hash, AuthSession.expires_at > now,
            ))
            # The optional client hint guards against a different account signing in
            # in a second tab. Identity always comes from the session record.
            expected = request.headers.get("x-saathi-account")
            if session and (expected is None or expected == session.user_id):
                seen = session.last_seen_at
                if seen is None or seen.replace(tzinfo=seen.tzinfo or now.tzinfo) <= now - LAST_SEEN_EVERY:
                    await db.execute(update(AuthSession).where(AuthSession.token_hash == token_hash).values(last_seen_at=now))
                    await db.commit()
                request.state.session_hash = token_hash
                bind_request(account=account_ref(session.user_id))
                return Account(id=session.user_id, email=session.email)
    raise HTTPException(401, "Sign in to continue.")


SignedInAccount = Annotated[Account, Depends(current_account)]


async def supabase_auth(path: str, payload: dict) -> httpx.Response:
    try:
        url = HttpUrl(settings.supabase_url)
    except ValidationError:
        raise HTTPException(503, "Email sign-in is currently unavailable.") from None
    if url.scheme != "https" or not settings.supabase_publishable_key:
        raise HTTPException(503, "Email sign-in is currently unavailable.")

    try:
        async with httpx.AsyncClient(timeout=settings.supabase_timeout_seconds) as client:
            response = await client.post(
                f"{str(url).rstrip('/')}/auth/v1/{path}",
                headers={"apikey": settings.supabase_publishable_key},
                json=payload,
            )
    except httpx.RequestError:
        raise HTTPException(503, "Email sign-in is temporarily unavailable. Try again shortly.") from None

    if response.status_code == 429:
        raise HTTPException(429, "Too many requests. Wait a minute and try again.")
    if path == "verify" and response.status_code in {400, 403, 422}:
        raise HTTPException(400, "That code is invalid or expired. Check it or request a new one.")
    if not response.is_success:
        raise HTTPException(503, "Email sign-in is temporarily unavailable. Try again shortly.")
    return response


@router.post("/request-code", dependencies=[Depends(require_site_origin), limit_by_ip("otp_ip")])
async def request_code(body: EmailRequest):
    enforce("otp_email", body.email.lower())
    await supabase_auth("otp", {"email": body.email.lower(), "create_user": True})
    return {"ok": True}


@router.post("/verify-code", dependencies=[Depends(require_site_origin), limit_by_ip("verify_ip")])
async def verify_code(body: VerifyRequest, request: Request, response: Response) -> Account:
    email = body.email.lower()
    enforce("verify_email", email)
    upstream = await supabase_auth("verify", {"email": email, "token": body.code, "type": "email"})
    try:
        verified = VerificationResponse.model_validate_json(upstream.content).user
    except ValidationError:
        raise HTTPException(503, "Email sign-in is temporarily unavailable. Try again shortly.") from None
    if verified.email.lower() != email:
        raise HTTPException(400, "That code could not be verified for this email.")
    account = Account(id=f"supabase:{verified.id}", email=email)
    token = token_urlsafe(32)
    previous = request_token_hash(request)
    now = utcnow()
    duration = timedelta(days=settings.auth_session_days)
    async with database.SessionLocal() as db:
        await db.execute(delete(AuthSession).where(AuthSession.expires_at <= now))
        if previous:
            await db.execute(delete(AuthSession).where(AuthSession.token_hash == previous))
        db.add(AuthSession(
            token_hash=sha256(token.encode()).hexdigest(), user_id=account.id,
            email=account.email, expires_at=now + duration, created_at=now, last_seen_at=now,
            client_label=sessions.client_label(request.headers.get("user-agent")),
        ))
        await db.commit()
    response.set_cookie(
        cookie_name(), token, max_age=int(duration.total_seconds()), path="/",
        secure=settings.auth_cookie_secure, httponly=True, samesite="lax",
    )
    return account


@router.get("/me")
async def me(account: SignedInAccount) -> Account:
    return account


@router.post("/logout")
async def logout(request: Request, response: Response, _account: SignedInAccount):
    token_hash = request_token_hash(request)
    if token_hash:
        async with database.SessionLocal() as db:
            await db.execute(delete(AuthSession).where(AuthSession.token_hash == token_hash))
            await db.commit()
    response.delete_cookie(cookie_name(), path="/", secure=settings.auth_cookie_secure,
                           httponly=True, samesite="lax")
    return {"ok": True}
