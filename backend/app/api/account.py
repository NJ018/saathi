"""The account's server data as a download (S16). Needs a recent email-code confirmation for "export".

`GET /account/export` describes the export; `GET /account/export/{category}` returns one page of a category,
with `next_cursor` until the last page. Nothing is stored: the browser assembles the file. Responses carry
`Cache-Control: no-store` like every API response (app.main).
"""
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from app.api.auth import SignedInAccount
from app.api.deps import DbSession, limit_account
from app.api.sessions import session_hash
from app.db.models import utcnow
from app.services import account_export as export
from app.services import sessions as sessions_service

router = APIRouter(prefix="/account", tags=["account"], dependencies=[limit_account("export")])
Category = Literal["account", "saved_details", "diary", "moods", "conversations", "groups", "games", "relax", "usage"]


@router.get("/export")
async def describe_export(account: SignedInAccount, request: Request, db: DbSession) -> dict:
    await sessions_service.require_recent(db, session_hash(request), account.id, "export")
    return {"format": export.FORMAT, "version": export.VERSION, "generated_at": export.stamp(utcnow()),
            "account": {"id": account.id, "email": account.email},
            "categories": [{"name": name, "description": description, "paged": name in export.PAGE}
                           for name, description in export.CATEGORIES.items()],
            "excluded": export.EXCLUDED, "limitations": export.LIMITATIONS}


@router.get("/export/{category}")
async def export_page(category: Category, account: SignedInAccount, request: Request, db: DbSession,
                      cursor: str | None = Query(None, max_length=400, pattern=r"^[A-Za-z0-9:_.~-]+$")) -> dict:
    await sessions_service.require_recent(db, session_hash(request), account.id, "export")
    try:
        page = await export.page(db, request.app.state.graph, category, account.id, account.email,
                                 session_hash(request), cursor)
    except ValueError:
        raise HTTPException(422, "That export page doesn't exist.") from None
    return {"category": category, "items": page.items, "next_cursor": page.next_cursor,
            "not_included": page.not_included or []}
