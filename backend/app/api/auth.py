from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Annotated
from uuid import UUID

import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, HttpUrl, ValidationError
from sqlalchemy import delete, select, update

from app.config import settings
from app.core.errors import AppError
from app.core.limits import enforce, limit_by_ip
from app.core.logging import account_ref, bind_request, log_event
from app.db import fence, session as database
from app.db.models import AccountDeletion, AuthSession, utcnow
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
    # Browser writes, including multipart audio and sign-in, must originate at JoySide AI.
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
            # A deletion removes the account's sessions; this also refuses one a restored backup brought back.
            deleting = session is not None and await db.scalar(
                select(AccountDeletion.user_id).where(AccountDeletion.user_id == session.user_id)) is not None
        # The optional client hint guards against a different account signing in
        # in a second tab. Identity always comes from the session record.
        expected = request.headers.get("x-saathi-account")
        if session and not deleting and (expected is None or expected == session.user_id):
            # From here on, every transaction this request makes, and every task it starts, is fenced to this
            # account (app.db.fence).
            fence.bind_account(session.user_id)
            seen = session.last_seen_at
            if seen is None or seen.replace(tzinfo=seen.tzinfo or now.tzinfo) <= now - LAST_SEEN_EVERY:
                async with database.SessionLocal() as db:
                    await db.execute(update(AuthSession).where(AuthSession.token_hash == token_hash).values(last_seen_at=now))
                    await db.commit()
            request.state.session_hash = token_hash
            bind_request(account=account_ref(session.user_id))
            return Account(id=session.user_id, email=session.email)
    raise HTTPException(401, "Sign in to continue.")


SignedInAccount = Annotated[Account, Depends(current_account)]


logger = logging.getLogger(__name__)
# Supabase's answer to a code request with `create_user` false for an address that has no account.
NO_ACCOUNT_CODES = {"otp_disabled", "signup_disabled", "user_not_found"}


def no_account(response: httpx.Response) -> bool:
    if response.status_code not in {400, 403, 404, 422}:
        return False
    try:
        body = response.json()
    except ValueError:
        return False
    if not isinstance(body, dict):
        return False
    message = str(body.get("msg") or body.get("message") or "").lower()
    return str(body.get("error_code") or "") in NO_ACCOUNT_CODES or "signups not allowed" in message


async def supabase_auth(path: str, payload: dict, *, invite_only: bool = False) -> httpx.Response | None:
    """Call Supabase Auth. With `invite_only` (a sign-in code request when AUTH_SIGNUPS=invite), an address with no
    account, or Supabase's limit on emails to one address, answers None instead of an error, so the response never
    shows whether an address has an account. Neither is logged with the address."""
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

    if invite_only and (no_account(response) or response.status_code == 429):
        reason = "provider_rate_limited" if response.status_code == 429 else "no_account"
        log_event(logger, "sign_in_code_not_sent", level=logging.WARNING if reason != "no_account" else logging.INFO,
                  reason=reason)
        return None
    if response.status_code == 429:
        raise HTTPException(429, "Too many requests. Wait a minute and try again.")
    if path == "verify" and response.status_code in {400, 403, 422}:
        raise HTTPException(400, "That code is invalid or expired. Check it or request a new one.")
    if not response.is_success:
        raise HTTPException(503, "Email sign-in is temporarily unavailable. Try again shortly.")
    return response


@router.post("/request-code", dependencies=[Depends(require_site_origin), limit_by_ip("otp_ip")])
async def request_code(body: EmailRequest):
    """Email a sign-in code. In invite-only mode (AUTH_SIGNUPS=invite, docs/DEPLOYMENT.md#beta-access) only an
    address that already has an account gets one, and every address gets the same answer."""
    email = body.email.lower()
    enforce("otp_email", email)
    invite_only = settings.auth_signups == "invite"
    await supabase_auth("otp", {"email": email, "create_user": not invite_only}, invite_only=invite_only)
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
    try:
        # Fenced to the account signing in: an account being deleted gets no new session, on any worker.
        with fence.account(account.id):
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
    except fence.AccountDeleting:
        raise AppError("This account is being deleted, so it can't be signed in to. If you saved the link to its "
                       "deletion status, open it to see how far it has got.", code="account_deleted",
                       status_code=403) from None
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
