from fastapi import APIRouter

from app.api.auth import SignedInAccount
from app.api.deps import DbSession
from app.schemas.usage import UsageSummary
from app.services import usage

router = APIRouter(prefix="/usage", tags=["usage"])


@router.get("", response_model=UsageSummary)
async def read_usage(account: SignedInAccount, db: DbSession) -> UsageSummary:
    """Today's provider usage and limits for the signed-in account (UTC day)."""
    return await usage.summary(db, account.id)
