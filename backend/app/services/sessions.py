"""Sign-in sessions and recent confirmation (docs/SETTINGS_PRIVACY.md#recent-confirmation-and-sessions-s11-s12).

A session is shown by a handle derived from its token hash, never the hash itself, with a coarse browser
label made at sign-in (the raw User-Agent and the address aren't kept). Sensitive actions need the user to
have confirmed with a fresh email code on this same session within `RECENT_AUTH_MINUTES` (at most 10), for
that action's purpose. Times come from the server's clock only.
"""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.errors import AppError
from app.db.models import AuthSession, utcnow
from app.repositories import sessions as repository

# What a confirmation can be for. Each is bound to one purpose; deleting the account uses its confirmation up.
# "conversations" covers deleting the conversation context JoySide AI's server keeps (app.api.conversations).
Purpose = Literal["export", "sessions", "conversations", "delete_account"]
SINGLE_USE: frozenset[str] = frozenset({"delete_account"})
LAST_SEEN_EVERY = timedelta(hours=1)

BROWSERS = (("Edge", r"Edg(e|A|iOS)?/"), ("Opera", r"OPR/"), ("Samsung Internet", r"SamsungBrowser/"),
            ("Firefox", r"Firefox/|FxiOS/"), ("Chrome", r"Chrome/|CriOS/"), ("Safari", r"Safari/"))
SYSTEMS = (("iPhone", r"iPhone"), ("iPad", r"iPad"), ("Android", r"Android"), ("Windows", r"Windows"),
           ("ChromeOS", r"CrOS"), ("macOS", r"Macintosh|Mac OS X"), ("Linux", r"Linux"))


def as_utc(moment: datetime | None) -> datetime | None:
    # SQLite hands back naive times; they were written in UTC.
    return moment.replace(tzinfo=timezone.utc) if moment and moment.tzinfo is None else moment


def handle_for(token_hash: str) -> str:
    """A stable, non-secret name for one session: it can't be turned back into the hash or the cookie."""
    return sha256(f"saathi-session:{token_hash}".encode()).hexdigest()[:24]


def client_label(user_agent: str | None) -> str | None:
    """"Chrome on macOS" and the like, or None when the browser doesn't say. Order matters: Edge and Opera
    also claim Chrome, Chrome claims Safari, iPhones claim Mac OS X and Android claims Linux."""
    if not user_agent:
        return None
    text = user_agent[:512]
    browser = next((name for name, pattern in BROWSERS if re.search(pattern, text)), None)
    system = next((name for name, pattern in SYSTEMS if re.search(pattern, text)), None)
    label = f"{browser} on {system}" if browser and system else browser or system
    return label[:48] if label else None


def provider_user_id(account_id: str) -> str | None:
    """The Supabase user an account belongs to, or None for an account that didn't come from email sign-in."""
    prefix, _, rest = account_id.partition(":")
    if prefix != "supabase":
        return None
    try:
        return str(UUID(rest))
    except ValueError:
        return None


def recent_window() -> timedelta:
    return timedelta(minutes=min(settings.recent_auth_minutes, 10))


@dataclass(frozen=True)
class SessionView:
    id: str
    current: bool
    client: str | None
    created_at: datetime | None
    last_seen_at: datetime | None
    expires_at: datetime


def describe(session: AuthSession, current_hash: str) -> SessionView:
    return SessionView(id=handle_for(session.token_hash), current=session.token_hash == current_hash,
                       client=session.client_label, created_at=as_utc(session.created_at),
                       last_seen_at=as_utc(session.last_seen_at), expires_at=as_utc(session.expires_at))


async def list_sessions(db: AsyncSession, user_id: str, current_hash: str) -> list[SessionView]:
    views = [describe(row, current_hash) for row in await repository.for_account(db, user_id, utcnow())]
    oldest = datetime.min.replace(tzinfo=timezone.utc)
    return sorted(views, key=lambda view: (not view.current, -(view.last_seen_at or oldest).timestamp()))


def recent_required(purpose: str) -> AppError:
    return AppError("Confirm it’s you with a code from your email first.", code="recent_auth_required",
                    status_code=403, extra={"purpose": purpose})


async def require_recent(db: AsyncSession, token_hash: str | None, user_id: str, purpose: str) -> None:
    """Allow the action only after a recent confirmation for `purpose` on this session. A single-use
    confirmation is used up here, atomically; the caller must commit before acting."""
    if not token_hash:
        raise recent_required(purpose)
    since = utcnow() - recent_window()
    if purpose in SINGLE_USE:
        allowed = await repository.consume(db, token_hash, user_id, purpose, since)
    else:
        allowed = await repository.has_grant(db, token_hash, user_id, purpose, since)
    if not allowed:
        raise recent_required(purpose)


async def has_recent(db: AsyncSession, token_hash: str | None, user_id: str, purpose: str) -> bool:
    """Whether this session holds a live confirmation for `purpose`. Never uses one up."""
    return bool(token_hash) and await repository.has_grant(db, token_hash, user_id, purpose, utcnow() - recent_window())


async def check_recent(db: AsyncSession, token_hash: str | None, user_id: str, purpose: str) -> None:
    """Like require_recent, but never uses a single-use confirmation up: a check before the action itself."""
    if not await has_recent(db, token_hash, user_id, purpose):
        raise recent_required(purpose)


async def revoke_session(db: AsyncSession, user_id: str, current_hash: str, handle: str) -> None:
    sessions = await repository.for_account(db, user_id, utcnow())
    match = next((row for row in sessions if handle_for(row.token_hash) == handle), None)
    if match is None:
        raise AppError("That session has already ended.", code="not_found", status_code=404)
    if match.token_hash == current_hash:
        raise AppError("Use Sign out to end the session in this browser.", code="current_session", status_code=409)
    await repository.revoke(db, user_id, [match.token_hash])
