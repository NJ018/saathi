"""Response shapes shared by routers."""
from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class FieldError(BaseModel):
    field: str
    message: str
    type: str


class ErrorResponse(BaseModel):
    """Body of every error response. `detail` is always a readable string."""

    detail: str
    code: str
    request_id: str | None = None
    errors: list[FieldError] | None = None


class Page(BaseModel, Generic[T]):
    """One page of a list. Pass `next_cursor` back as `cursor` until it is null."""

    items: list[T]
    next_cursor: str | None = None


class Ok(BaseModel):
    ok: bool = True
