"""Keyset (cursor) pagination for account-scoped list endpoints.

Cursors are opaque positions, not credentials: always scope the statement to the
signed-in account before paginating, so a modified cursor cannot reach other data.
"""
import base64
import binascii
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any

from fastapi import Depends, Query
from sqlalchemy import Select, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


class InvalidCursor(AppError):
    code = "invalid_cursor"
    detail = "This page link is no longer valid. Reload the list."


@dataclass(frozen=True)
class PageParams:
    limit: int = DEFAULT_PAGE_SIZE
    cursor: str | None = None


def page_params(
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
) -> PageParams:
    return PageParams(limit=limit, cursor=cursor or None)


PageQuery = Annotated[PageParams, Depends(page_params)]


def encode_cursor(sort_value: Any, row_id: Any) -> str:
    if isinstance(sort_value, datetime):
        value = {"t": "datetime", "v": sort_value.isoformat()}
    else:
        value = {"t": "raw", "v": sort_value}
    raw = json.dumps({**value, "id": row_id}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[Any, Any]:
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        value = datetime.fromisoformat(payload["v"]) if payload["t"] == "datetime" else payload["v"]
        if payload["t"] not in {"datetime", "raw"} or not isinstance(payload["id"], (str, int)):
            raise ValueError
        return value, payload["id"]
    except (binascii.Error, ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise InvalidCursor() from None


async def paginate(db: AsyncSession, statement: Select, *, sort_column, id_column,
                   params: PageParams, descending: bool = True) -> tuple[list, str | None]:
    """Return one page of ORM rows ordered by (sort_column, id_column) and the next cursor."""
    if params.cursor:
        value, last_id = decode_cursor(params.cursor)
        if descending:
            statement = statement.where(or_(sort_column < value, and_(sort_column == value, id_column < last_id)))
        else:
            statement = statement.where(or_(sort_column > value, and_(sort_column == value, id_column > last_id)))
    order = (sort_column.desc(), id_column.desc()) if descending else (sort_column.asc(), id_column.asc())
    rows = list((await db.scalars(statement.order_by(*order).limit(params.limit + 1))).all())
    if len(rows) <= params.limit:
        return rows, None
    rows = rows[:params.limit]
    last = rows[-1]
    return rows, encode_cursor(getattr(last, sort_column.key), getattr(last, id_column.key))
