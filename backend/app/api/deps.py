"""Shared dependencies for routers: database sessions and account-scoped request limits.

New routers should take `account: SignedInAccount` for identity (cookie session,
Origin check on writes, X-Saathi-Account hint) and `db: DbSession` for storage,
and pass `account.id` to services so every private query is account-scoped.
"""
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import SignedInAccount
from app.core.limits import enforce
from app.db import session as database

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


async def get_db() -> AsyncIterator[AsyncSession]:
    async with database.SessionLocal() as db:
        yield db


DbSession = Annotated[AsyncSession, Depends(get_db)]


def limit_account(name: str):
    """Dependency applying the `rate_limit_<name>` rule to the signed-in account."""
    async def dependency(account: SignedInAccount) -> None:
        enforce(name, account.id)
    return Depends(dependency)


async def limit_account_writes(request: Request, account: SignedInAccount) -> None:
    """Router-level dependency: apply `rate_limit_writes` to the account's non-read requests."""
    if request.method not in SAFE_METHODS:
        enforce("writes", account.id)


AccountWriteLimit = Depends(limit_account_writes)
