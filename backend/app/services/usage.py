"""Daily Groq and ElevenLabs budgets, per account and across all accounts.

Callers reserve budget before a provider call and release it if the call fails,
so concurrent requests cannot overshoot a limit. Counters are per UTC day and
hold quantities only. Each operation commits its own short transaction so a
reservation is visible to other workers immediately.

Turns that the local crisis check routes to the fixed crisis reply make no
provider call and are never reserved or blocked (see app.api.chat).

An account being deleted can't write its own counters (app.db.fence). A reservation it held is still given
back, and usage measured after its last call still counted, in the total across all accounts, so global
budgets stay exact.
"""
import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from math import ceil

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.errors import UsageLimitError
from app.core.logging import log_event
from app.db import fence
from app.db.models import utcnow
from app.repositories import usage as repository
from app.schemas.usage import UsageMeter, UsageSummary

logger = logging.getLogger(__name__)
ALL_ACCOUNTS = "*"


@dataclass(frozen=True)
class Meter:
    provider: str
    metric: str
    account_setting: str
    global_setting: str
    noun: str


CHAT_TURNS = Meter("groq", "chat_turns", "usage_daily_chat_turns", "usage_global_daily_chat_turns", "message")
CHAT_TOKENS = Meter("groq", "chat_tokens", "usage_daily_chat_tokens", "usage_global_daily_chat_tokens", "message")
VOICE_NOTES = Meter("groq", "voice_notes", "usage_daily_voice_notes", "usage_global_daily_voice_notes", "voice note")
TTS_CHARACTERS = Meter("elevenlabs", "tts_characters", "usage_daily_tts_characters",
                       "usage_global_daily_tts_characters", "spoken reply")
METERS = (CHAT_TURNS, CHAT_TOKENS, VOICE_NOTES, TTS_CHARACTERS)


@dataclass(frozen=True)
class Reservation:
    user_id: str
    meter: Meter
    amount: int
    day: date


def usage_day(now: datetime | None = None) -> date:
    return (now or utcnow()).astimezone(timezone.utc).date()


def seconds_until_reset(now: datetime | None = None) -> int:
    now = (now or utcnow()).astimezone(timezone.utc)
    midnight = datetime.combine(now.date() + timedelta(days=1), time.min, tzinfo=timezone.utc)
    return max(1, ceil((midnight - now).total_seconds()))


def limits(meter: Meter) -> tuple[int | None, int | None]:
    """Return (per-account, all-accounts) limits. None means unlimited."""
    if not settings.usage_limits_enabled:
        return None, None
    account, total = getattr(settings, meter.account_setting), getattr(settings, meter.global_setting)
    return account or None, total or None


def _reset_phrase(seconds: int) -> str:
    hours = ceil(seconds / 3600)
    return "in under an hour" if hours <= 1 else f"in about {hours} hours"


def limit_error(meter: Meter, scope: str) -> UsageLimitError:
    retry_after = seconds_until_reset()
    when = _reset_phrase(retry_after)
    if scope == "account":
        detail = f"You've reached today's {meter.noun} limit. It resets {when}."
        if meter is VOICE_NOTES:
            detail += " You can still type a message."
    else:
        detail = f"JoySide AI has reached today's {meter.noun} capacity. Please try again {when}."
    return UsageLimitError(retry_after, detail)


async def reserve(db: AsyncSession, user_id: str, meter: Meter, amount: int = 1, *,
                  raise_on_limit: bool = True) -> Reservation | None:
    """Reserve `amount` for today. On a limit, raise 429 or return None when raise_on_limit is false."""
    day = usage_day()
    account_limit, global_limit = limits(meter)
    used = await repository.add(db, user_id, day, meter.provider, meter.metric, amount)
    total = await repository.add(db, ALL_ACCOUNTS, day, meter.provider, meter.metric, amount)
    scope = ("account" if account_limit is not None and used > account_limit
             else "global" if global_limit is not None and total > global_limit else None)
    if scope:
        await db.rollback()
        log_event(logger, "usage_limit_reached", level=logging.WARNING,
                  provider=meter.provider, metric=meter.metric, scope=scope)
        if raise_on_limit:
            raise limit_error(meter, scope)
        return None
    await db.commit()
    return Reservation(user_id, meter, amount, day)


async def release(db: AsyncSession, reservation: Reservation | None) -> None:
    """Return a reservation after a failed provider call. Never masks the original error."""
    if reservation is None:
        return
    try:
        for user_id in (reservation.user_id, ALL_ACCOUNTS):
            await repository.add(db, user_id, reservation.day, reservation.meter.provider,
                                 reservation.meter.metric, -reservation.amount)
        await db.commit()
    except fence.AccountDeleting:
        await db.rollback()
        await _total_only(db, reservation.day, reservation.meter, -reservation.amount)
    except Exception:
        await db.rollback()
        logger.warning("usage_release_failed", exc_info=True)


async def _total_only(db: AsyncSession, day: date, meter: "Meter", amount: int) -> None:
    """The all-accounts total alone, for an account being deleted. Not the account's data, so outside its fence."""
    try:
        with fence.lifted():
            await repository.add(db, ALL_ACCOUNTS, day, meter.provider, meter.metric, amount)
            await db.commit()
    except Exception:
        await db.rollback()
        logger.warning("usage_release_failed", exc_info=True)


async def record(db: AsyncSession, user_id: str, meter: Meter, amount: int) -> None:
    """Record usage measured after a call, such as model tokens."""
    if amount <= 0:
        return
    day = usage_day()
    try:
        for scope in (user_id, ALL_ACCOUNTS):
            await repository.add(db, scope, day, meter.provider, meter.metric, amount)
        await db.commit()
    except fence.AccountDeleting:
        await db.rollback()
        await _total_only(db, day, meter, amount)
        raise


async def ensure_available(db: AsyncSession, user_id: str, meter: Meter) -> None:
    """Raise 429 when a post-measured budget (such as tokens) is already spent today."""
    account_limit, global_limit = limits(meter)
    if account_limit is None and global_limit is None:
        return
    day, key = usage_day(), (meter.provider, meter.metric)
    if account_limit is not None and (await repository.quantities(db, user_id, day)).get(key, 0) >= account_limit:
        raise limit_error(meter, "account")
    if global_limit is not None and (await repository.quantities(db, ALL_ACCOUNTS, day)).get(key, 0) >= global_limit:
        raise limit_error(meter, "global")


async def summary(db: AsyncSession, user_id: str) -> UsageSummary:
    """The account's own usage today. Totals across accounts stay private to operators."""
    day = usage_day()
    used = await repository.quantities(db, user_id, day)
    meters = []
    for meter in METERS:
        account_limit, _ = limits(meter)
        quantity = used.get((meter.provider, meter.metric), 0)
        meters.append(UsageMeter(
            provider=meter.provider, metric=meter.metric, used=quantity, limit=account_limit,
            remaining=None if account_limit is None else max(0, account_limit - quantity),
        ))
    return UsageSummary(
        date=day, resets_at=datetime.combine(day + timedelta(days=1), time.min, tzinfo=timezone.utc),
        limits_enabled=settings.usage_limits_enabled, meters=meters,
    )


async def prune_expired(db: AsyncSession) -> int:
    """Daily counters and per-message usage records are kept for `USAGE_RETENTION_DAYS` (90 by default)."""
    removed = await repository.delete_before(db, usage_day() - timedelta(days=settings.usage_retention_days))
    removed += await repository.delete_events_before(db, utcnow() - timedelta(days=settings.usage_retention_days))
    await repository.clear_crisis_flags(db)
    await db.commit()
    return removed
