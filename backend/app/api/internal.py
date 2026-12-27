"""Operator-only endpoints. Disabled (404) unless METRICS_TOKEN is configured."""
import secrets

from fastapi import APIRouter, Header

from app.config import settings
from app.core.errors import AppError, NotFoundError
from app.services import provider_gate
from app.services.metrics import metrics

router = APIRouter(prefix="/internal", tags=["internal"], include_in_schema=False)


def require_metrics_token(authorization: str) -> None:
  token = settings.metrics_token.strip()
  if not token:
    raise NotFoundError()
  scheme, _, supplied = authorization.partition(" ")
  if scheme.lower() != "bearer" or not secrets.compare_digest(supplied.strip().encode(), token.encode()):
    raise AppError("A valid metrics token is required.", code="unauthenticated", status_code=401,
                   headers={"WWW-Authenticate": "Bearer"})


@router.get("/metrics")
async def read_metrics(authorization: str = Header(default="")) -> dict:
  """Conversation counts, latency, token usage and estimated cost for this process, and the provider cap's places
  in use and waiting. No content."""
  require_metrics_token(authorization)
  return {**metrics.snapshot(), "provider_gate": provider_gate.snapshot()}
