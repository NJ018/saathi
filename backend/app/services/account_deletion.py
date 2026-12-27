"""Deleting an account (docs/SETTINGS_PRIVACY.md#account-deletion).

Starting a deletion (`start`), from the signed-in account, after a fresh single-use email-code confirmation:

1. The ledger records the intent (fsynced). If it can't, nothing changes and the request is refused.
2. One database transaction, outside any account's fence: the account's advisory lock taken exclusively
   (PostgreSQL), so every transaction already running for it finishes first; the confirmation used up; the
   marker inserted; every sign-in session removed. From its commit on, nothing can be written for the account
   on any worker (app.db.fence) and it can't sign in.
3. The ledger records the acceptance. If it can't, the request still succeeds: the marker is the fence, and
   the worker writes the acceptance before it erases anything.

The browser made the status token before asking and keeps it; the server keeps only its SHA-256, so a
response that never arrived costs nothing: `status(token)` answers without a session.

The worker (`DeletionWorker`) then takes each deletion through its stages, under a lease it renews and checks
in every transaction that records progress:

  accept -> erase -> checkpoints -> verify -> provider -> confirm -> record -> done

`erase` deletes the account's rows table by table in batches; `checkpoints` removes every LangGraph thread
of the account (exact prefix, every namespace and pending write); `verify` counts both again and goes back
to `erase` if anything is left; `provider` deletes the Supabase identity after checking it is exactly this
account's; `confirm` checks Supabase no longer has it; `record` writes `completed` to the ledger, and only
then is the deletion marked completed. A failed stage is retried with backoff. Nothing reports completion
while a stage is unfinished. Completed markers (and their ledger entries) are kept for the confirmed backup
horizon plus a margin, so a restored backup can be reconciled (`python -m app.accounts`).
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import uuid4

from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.errors import AppError
from app.core.logging import log_event
from app.db import fence, session as database
from app.db.models import AccountDeletion, utcnow
from app.graph import checkpoint_store as store
from app.repositories import account_deletion as repository
from app.repositories import sessions as session_repository
from app.services import conversations, sessions, turns
from app.services.deletion_ledger import Entry, Ledger, LedgerCorrupt, LedgerUnavailable
from app.services.ledger_guard import guard
from app.services.supabase_admin import ProviderUncertain, SupabaseAdmin

logger = logging.getLogger(__name__)

CONFIRMATION = "delete my account"
PURPOSE = "delete_account"
STAGES = ("accept", "erase", "checkpoints", "verify", "provider", "confirm", "record", "done")
MAX_BACKOFF_SECONDS = 6 * 3600
MAX_CLAIMS_PER_TICK = 100

# The provider that deletes sign-in identities. Tests and the isolated browser harness put a double here; no
# setting can replace it, so a production configuration can't skip the stage.
provider = None


def get_provider():
    return provider if provider is not None else SupabaseAdmin()


def ledger() -> Ledger | None:
    """The deployment's verified ledger, or None. Deletion runs only with one (app.services.ledger_guard)."""
    return guard.ledger if guard.state in ("verified", "operator") else None


async def record(book: Ledger, event: str, deletion_id: str, account_id: str, at: datetime,
                 status_hash: str | None = None) -> None:
    """Append one event, never over a line the database has recorded, then move the watermark. A ledger whose
    integrity fails here fails the guard, which stops the backend serving (app.core.middleware)."""
    try:
        await book.append(event, deletion_id, account_id, at, status_hash, committed_seq=guard.committed_seq())
    except LedgerCorrupt as problem:
        guard.fail(problem.reason)
        raise LedgerUnavailable(problem.reason) from None
    await guard.appended()


# --- Availability --------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Availability:
    available: bool
    reasons: tuple[str, ...] = ()


def availability() -> Availability:
    """Deletion runs only when every stage can: the identity provider, the ledger and a confirmed backup horizon."""
    reasons = []
    chosen = get_provider()
    if not (chosen.configured() if hasattr(chosen, "configured") else True):
        reasons.append("provider_not_configured")
    if guard.failed:
        reasons.append("ledger_unavailable")
    elif guard.state not in ("verified", "operator"):
        reasons.append("ledger_not_bound")
    if settings.account_deletion_backup_days < 1:
        reasons.append("backup_horizon_not_confirmed")
    return Availability(not reasons, tuple(reasons))


def retention() -> timedelta:
    return timedelta(days=settings.account_deletion_backup_days + settings.account_deletion_margin_days)


class DeletionUnavailable(AppError):
    status_code = 503
    code = "deletion_unavailable"
    detail = ("Account deletion isn’t available on this JoySide AI server yet. Nothing was changed. You can still "
              "download your data and delete what JoySide AI keeps for each feature.")


class DeletionStarted(AppError):
    status_code = 409
    code = "deletion_started"
    detail = "This account’s deletion has already started. Use the status link from that request to follow it."


# --- Status tokens -------------------------------------------------------------------------------------------

def token_hash(token: str) -> str | None:
    """SHA-256 of a well-formed status token (32 random bytes, base64url, no padding), or None."""
    if len(token) != 43:
        return None
    try:
        raw = base64.urlsafe_b64decode(token + "=")
    except (binascii.Error, ValueError):
        return None
    if len(raw) != 32 or base64.urlsafe_b64encode(raw).rstrip(b"=").decode() != token:
        return None
    return sha256(raw).hexdigest()


@dataclass(frozen=True)
class Status:
    state: str                  # "in_progress" or "completed"
    step: str                   # "received", "erasing", "signing_in", "finishing" or "completed"
    requested_at: datetime
    completed_at: datetime | None
    # Until when this status can be looked up (completed deletions only).
    available_until: datetime | None = None


STEP = {"accept": "received", "erase": "erasing", "checkpoints": "erasing", "verify": "erasing",
        "provider": "signing_in", "confirm": "signing_in", "record": "finishing", "done": "completed"}


def as_utc(moment: datetime | None) -> datetime | None:
    return moment.replace(tzinfo=timezone.utc) if moment and moment.tzinfo is None else moment


def minute(moment: datetime | None) -> datetime | None:
    return as_utc(moment).replace(second=0, microsecond=0) if moment else None


def describe(row: AccountDeletion) -> Status:
    if row.status == "completed":
        return Status("completed", "completed", minute(row.requested_at), minute(row.completed_at),
                      minute(as_utc(row.completed_at) + retention()))
    # A quarantined deletion is waiting for an operator; to the account it is still in progress.
    return Status("in_progress", STEP.get(row.stage, "received"), minute(row.requested_at), None)


async def status(token: str) -> Status:
    digest = token_hash(token)
    if digest is None:
        raise unknown_status()
    async with database.SessionLocal() as db:
        row = await repository.by_token(db, digest)
        await db.commit()
    if row is None:
        raise unknown_status()
    return describe(row)


def unknown_status() -> AppError:
    return AppError("This deletion status link isn’t valid, or has expired.", code="not_found", status_code=404)


# --- Starting ------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Started:
    status: Status
    replayed: bool = False


def check_request(confirmation: str, token: str) -> str:
    if " ".join(confirmation.split()).lower() != CONFIRMATION:
        raise AppError(f'Type "{CONFIRMATION}" to confirm.', code="confirmation_required", status_code=422)
    digest = token_hash(token)
    if digest is None:
        raise AppError("The deletion request is missing its status token.", code="validation_error", status_code=422)
    return digest


async def start(user_id: str, session_hash: str, confirmation: str, token: str) -> Started:
    digest = check_request(confirmation, token)
    current = availability()
    if not current.available:
        log_event(logger, "account_deletion_unavailable", level=logging.WARNING, reasons=",".join(current.reasons))
        raise DeletionUnavailable()
    async with database.SessionLocal() as db:
        existing = await repository.get(db, user_id)
        if existing is None:
            # Checked again, and used up, inside the transaction below; this keeps unconfirmed requests out of
            # the ledger.
            await sessions.check_recent(db, session_hash, user_id, PURPOSE)
        await db.commit()
    if existing is not None:
        return replay(existing, digest)

    book, deletion_id, now = ledger(), str(uuid4()), utcnow()
    await record(book, "intent", deletion_id, user_id, now, digest)
    try:
        await accept(user_id, session_hash, deletion_id, digest, now)
    except _NotCommitted as failure:
        # The transaction rolled back before committing: the database never accepted this intent.
        await close_intent(book, deletion_id, user_id)
        if isinstance(failure.error, (IntegrityError, DeletionStarted)):
            async with database.SessionLocal() as db:
                existing = await repository.get(db, user_id)
                await db.commit()
            if existing is not None:
                return replay(existing, digest)
        raise failure.error from None
    except Exception:
        # The commit failed to answer, so it may have gone through. Only the marker can say.
        if not await committed(book, deletion_id, user_id):
            raise
    # From here the deletion is accepted, whatever happens to the ledger.
    try:
        await record(book, "accepted", deletion_id, user_id, utcnow(), digest)
    except LedgerUnavailable:
        log_event(logger, "account_deletion_ledger_deferred", level=logging.WARNING)
    forget_in_memory(user_id)
    log_event(logger, "account_deletion_accepted")
    wake()
    return Started(Status("in_progress", "received", minute(now), None))


def replay(existing: AccountDeletion, digest: str) -> Started:
    if existing.status_token_hash != digest:
        raise DeletionStarted()
    return Started(describe(existing), replayed=True)


class _NotCommitted(Exception):
    def __init__(self, error: Exception):
        self.error = error


async def accept(user_id: str, session_hash: str, deletion_id: str, digest: str, now: datetime) -> None:
    with fence.lifted():
        db = database.SessionLocal()
        try:
            try:
                connection = await db.connection()
                if connection.dialect.name == "postgresql":
                    await connection.run_sync(lambda sync: fence.take_exclusive_lock(sync, user_id))
                if await repository.get(db, user_id) is not None:
                    raise DeletionStarted()          # another request got here first: replayed below
                await sessions.require_recent(db, session_hash, user_id, PURPOSE)
                db.add(AccountDeletion(
                    user_id=user_id, deletion_id=deletion_id, status="pending", stage="accept", attempts=0,
                    provider_status="pending" if sessions.provider_user_id(user_id) else "not_applicable",
                    status_token_hash=digest, requested_at=now, next_run_at=now, updated_at=now,
                ))
                await db.flush()
                await session_repository.revoke_all(db, user_id)
            except Exception as error:
                await db.rollback()
                raise _NotCommitted(error) from None
            # A failure from here on may have committed: the intent stays open, and the worker settles it by
            # whether the marker exists.
            await db.commit()
        finally:
            await db.close()


async def committed(book: Ledger, deletion_id: str, user_id: str) -> bool:
    """After a commit that raised: True if the marker is there. If it certainly isn't, the intent is closed.
    If the check fails too, the intent stays open for the worker (which finds the marker) or an operator."""
    try:
        with fence.lifted():
            async with database.SessionLocal() as db:
                connection = await db.connection()
                if connection.dialect.name == "postgresql":
                    # Waits for the accepting transaction, if the server is still finishing it.
                    await connection.run_sync(lambda sync: fence.take_exclusive_lock(sync, user_id))
                row = await repository.get(db, user_id)
                await db.commit()
    except Exception as error:
        log_event(logger, "account_deletion_commit_unknown", level=logging.ERROR, reason=type(error).__name__)
        return False
    if row is not None and row.deletion_id == deletion_id:
        return True
    await close_intent(book, deletion_id, user_id)
    return False


# Intents this process saw roll back but couldn't close in the ledger then. The worker closes them. After a
# restart they stay open: nothing else proves them unaccepted (docs/SETTINGS_PRIVACY.md#failure-matrix).
_unclosed: dict[str, str] = {}


async def close_intent(book: Ledger, deletion_id: str, user_id: str) -> None:
    try:
        await record(book, "aborted", deletion_id, user_id, utcnow())
    except LedgerUnavailable:
        _unclosed[deletion_id] = user_id
        log_event(logger, "account_deletion_ledger_deferred", level=logging.WARNING)


def forget_in_memory(user_id: str) -> None:
    """Replies this process keeps for a minute or two in case a turn is retried. Other processes' copies
    expire on their own within that time."""
    turns.forget_threads(f"{user_id}:")


# --- The worker ----------------------------------------------------------------------------------------------

class LeaseLost(Exception):
    """Another worker holds the deletion now, or the lease ran out: this one stops and records nothing."""


class StageFailed(Exception):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def backoff(attempts: int) -> timedelta:
    return timedelta(seconds=min(30 * 2 ** min(attempts, 20), MAX_BACKOFF_SECONDS))


_wake: asyncio.Event | None = None


def wake() -> None:
    if _wake is not None:
        _wake.set()


@dataclass
class DeletionWorker:
    saver: object
    claim_id: str = field(default_factory=lambda: str(uuid4()))
    stopping: bool = False
    task: asyncio.Task | None = None

    @property
    def lease(self) -> timedelta:
        return timedelta(seconds=settings.account_deletion_lease_seconds)

    def start(self) -> None:
        global _wake
        _wake = asyncio.Event()
        self.task = asyncio.create_task(self._loop(), name="account-deletion-worker")

    async def stop(self) -> None:
        """Finish the current batch, hand back the claim and stop."""
        global _wake
        self.stopping = True
        wake()
        if self.task is not None:
            try:
                await asyncio.wait_for(asyncio.shield(self.task), timeout=settings.supabase_timeout_seconds + 5)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self.task.cancel()
        _wake = None

    async def _loop(self) -> None:
        with fence.lifted():
            while not self.stopping:
                try:
                    await self.tick()
                except Exception as error:      # the loop must outlive any one failure
                    log_event(logger, "account_deletion_worker_failed", level=logging.ERROR,
                              reason=type(error).__name__)
                if self.stopping:
                    break
                try:
                    await asyncio.wait_for(_wake.wait(), timeout=settings.account_deletion_worker_seconds)
                except asyncio.TimeoutError:
                    pass
                if _wake is not None:
                    _wake.clear()

    async def tick(self) -> int:
        """One pass: settle the ledger, run every due deletion, purge deleted conversations, forget old markers.
        The number of deletions it worked on."""
        with fence.lifted():
            worked = 0
            ready = availability()
            if ready.available:
                await sync_ledger()
            elif await pending_count():
                log_event(logger, "account_deletion_unavailable", level=logging.WARNING,
                          reasons=",".join(ready.reasons))
            # A ledger whose integrity fails during the pass (even in sync_ledger, above) stops it at once.
            while ready.available and not guard.failed and not self.stopping and worked < MAX_CLAIMS_PER_TICK:
                async with database.SessionLocal() as db:
                    now = utcnow()
                    claimed = await repository.claim(db, self.claim_id, now, now + self.lease)
                    await db.commit()
                if not claimed:
                    break
                worked += 1
                await self.run(claimed[0])
            if not self.stopping:
                await conversations.purge_all_pending(self.saver)
                await prune()
            return worked

    # --- One deletion ----------------------------------------------------------------------------------------

    async def run(self, user_id: str) -> None:
        try:
            while not self.stopping:
                row = await self._row(user_id)
                if row is None or row.claim_id != self.claim_id or row.status != "pending":
                    return
                if row.stage == "done":
                    return
                await STAGE_RUNNERS[row.stage](self, row)
            await self._hand_back(user_id)
        except LeaseLost:
            log_event(logger, "account_deletion_lease_lost", level=logging.WARNING)
        except StageFailed as failure:
            await self._retry_later(user_id, failure.reason)
        except Exception as error:
            await self._retry_later(user_id, type(error).__name__[:48])

    async def _row(self, user_id: str) -> AccountDeletion | None:
        async with database.SessionLocal() as db:
            row = await repository.get(db, user_id)
            await db.commit()
        return row

    async def advance(self, db, user_id: str, **values) -> None:
        """Record progress in `db`'s transaction, which the caller then commits. Raises LeaseLost (after rolling
        back the whole transaction) if this worker no longer holds a live lease."""
        now = utcnow()
        if not await repository.advance(db, user_id, self.claim_id, now, now + self.lease, **values):
            await db.rollback()
            raise LeaseLost()

    async def step(self, user_id: str, **values) -> None:
        async with database.SessionLocal() as db:
            await self.advance(db, user_id, **values)
            await db.commit()

    async def _retry_later(self, user_id: str, reason: str) -> None:
        row = await self._row(user_id)
        attempts = row.attempts if row else 0
        async with database.SessionLocal() as db:
            now = utcnow()
            released = await repository.release(db, user_id, self.claim_id, now, now + backoff(attempts), reason)
            await db.commit()
        if released:
            log_event(logger, "account_deletion_retry", level=logging.WARNING, reason=reason,
                      attempts=attempts + 1)

    async def _hand_back(self, user_id: str) -> None:
        """On shutdown: give the claim up without counting an attempt, so another worker can go on at once."""
        async with database.SessionLocal() as db:
            now = utcnow()
            if await repository.advance(db, user_id, self.claim_id, now, now):
                await db.commit()

    # --- Stages ----------------------------------------------------------------------------------------------

    async def stage_accept(self, row: AccountDeletion) -> None:
        # Nothing is erased before the ledger knows: a restored backup must be able to find this deletion.
        book = ledger()
        try:
            if book is None:
                raise LedgerUnavailable("ledger_not_bound")
            entry = (await book.entries()).get(row.deletion_id)
            if entry is None or entry.state not in ("accepted", "completed"):
                await record(book, "accepted", row.deletion_id, row.user_id, utcnow(), row.status_token_hash)
        except LedgerUnavailable:
            raise StageFailed("ledger_unavailable") from None
        except LedgerCorrupt as problem:
            log_event(logger, "account_deletion_ledger_corrupt", level=logging.CRITICAL)
            guard.fail(problem.reason)
            raise StageFailed("ledger_corrupt") from None
        await self.step(row.user_id, stage="erase")

    async def stage_erase(self, row: AccountDeletion) -> None:
        size = settings.account_deletion_batch_rows
        for table, column, condition in repository.plan(row.user_id):
            while not self.stopping:
                async with database.SessionLocal() as db:
                    removed = await repository.erase_batch(db, column, condition, size)
                    await self.advance(db, row.user_id)
                    await db.commit()
                if removed < size:
                    break
            if self.stopping:
                return
        await self.step(row.user_id, stage="checkpoints")

    async def stage_checkpoints(self, row: AccountDeletion) -> None:
        prefix, previous = f"{row.user_id}:", None
        while not self.stopping:
            ids = await store.thread_ids(self.saver, prefix, "", conversations.BATCH)
            if not ids:
                break
            if ids == previous:
                raise StageFailed("checkpoints_left")
            previous = ids
            for thread_id in ids:
                await self.saver.adelete_thread(thread_id)
            await self.step(row.user_id)            # renews the lease, and stops a worker that lost it
        if not self.stopping:
            await self.step(row.user_id, stage="verify")

    async def stage_verify(self, row: AccountDeletion) -> None:
        left_rows = await self._remaining(row.user_id)
        left_checkpoints = await store.count_prefix(self.saver, f"{row.user_id}:")
        if left_rows or left_checkpoints:
            log_event(logger, "account_deletion_verify_found", level=logging.WARNING,
                      tables=",".join(sorted(left_rows)), checkpoints=left_checkpoints)
            await self.step(row.user_id, stage="erase", last_error="verify_found_rows")
            raise StageFailed("verify_found_rows")
        await self.step(row.user_id, stage="provider" if row.provider_status == "pending" else
                        "confirm" if row.provider_status in ("deleted", "absent") else "record")

    async def _remaining(self, user_id: str) -> dict[str, int]:
        async with database.SessionLocal() as db:
            counts = await repository.remaining(db, user_id)
            await db.commit()
        return counts

    async def stage_provider(self, row: AccountDeletion) -> None:
        identity = sessions.provider_user_id(row.user_id)
        if identity is None:
            await self.step(row.user_id, stage="record", provider_status="not_applicable")
            return
        chosen = get_provider()
        try:
            await self.step(row.user_id)                 # a fresh lease covers the calls below
            found = await chosen.find(identity)
            result = "absent" if found == "absent" else await chosen.delete(identity)
        except ProviderUncertain as uncertain:
            raise StageFailed(uncertain.reason) from None
        await self.step(row.user_id, stage="confirm", provider_status=result)

    async def stage_confirm(self, row: AccountDeletion) -> None:
        identity = sessions.provider_user_id(row.user_id)
        if identity is not None:
            try:
                await self.step(row.user_id)
                found = await get_provider().find(identity)
            except ProviderUncertain as uncertain:
                raise StageFailed(uncertain.reason) from None
            if found != "absent":
                await self.step(row.user_id, stage="provider", provider_status="pending")
                raise StageFailed("provider_still_present")
        await self.step(row.user_id, stage="record")

    async def stage_record(self, row: AccountDeletion) -> None:
        try:
            book = ledger()
            if book is None:
                raise LedgerUnavailable("ledger_not_bound")
            await record(book, "completed", row.deletion_id, row.user_id, utcnow(), row.status_token_hash)
        except LedgerUnavailable:
            raise StageFailed("ledger_unavailable") from None
        async with database.SessionLocal() as db:
            if not await repository.complete(db, row.user_id, self.claim_id, utcnow()):
                await db.rollback()
                raise LeaseLost()
            await db.commit()
        log_event(logger, "account_deletion_completed")


STAGE_RUNNERS = {
    "accept": DeletionWorker.stage_accept, "erase": DeletionWorker.stage_erase,
    "checkpoints": DeletionWorker.stage_checkpoints, "verify": DeletionWorker.stage_verify,
    "provider": DeletionWorker.stage_provider, "confirm": DeletionWorker.stage_confirm,
    "record": DeletionWorker.stage_record,
}


# --- Keeping the ledger and the markers in step --------------------------------------------------------------

async def sync_ledger() -> None:
    """Bring the ledger up to what the database proves: `accepted` (or `completed`) for markers it doesn't show
    yet, and `aborted` for intents known never to have been accepted, because this process saw the rollback
    or a later deletion of the same account was accepted. Any other intent without a marker stays open: an
    older one can't be told apart from an acceptance a restored database has forgotten, so reconciling
    quarantines it, or an operator releases it. Open intents and deletions missing from the database are
    reported by count. A corrupt ledger is reported and left alone."""
    book = ledger()
    if book is None:
        return
    try:
        entries = await book.entries()
    except LedgerCorrupt as problem:
        log_event(logger, "account_deletion_ledger_corrupt", level=logging.CRITICAL)
        guard.fail(problem.reason)
        return
    except LedgerUnavailable:
        log_event(logger, "account_deletion_ledger_unavailable", level=logging.ERROR)
        return
    markers = await markers_by_deletion()
    try:
        for deletion_id, row in markers.items():
            entry = entries.get(deletion_id)
            wanted = {"pending": "accepted", "completed": "completed"}.get(row.status)
            if wanted and (entry is None or (entry.state != "completed" and entry.state != wanted)):
                await record(book, wanted, deletion_id, row.user_id, utcnow(), row.status_token_hash)
        for deletion_id, user_id in list(_unclosed.items()):
            if deletion_id not in markers:
                await record(book, "aborted", deletion_id, user_id, utcnow())
            _unclosed.pop(deletion_id, None)
        for entry in superseded(entries, markers):
            await record(book, "aborted", entry.deletion_id, entry.account_id, utcnow())
    except LedgerUnavailable:
        log_event(logger, "account_deletion_ledger_unavailable", level=logging.ERROR)
        return
    if waiting := unresolved(entries, markers):
        log_event(logger, "account_deletion_intents_unresolved", level=logging.WARNING, count=len(waiting))
    if behind := missing_from_database(entries, markers):
        log_event(logger, "account_deletion_database_behind", level=logging.CRITICAL, count=len(behind))


async def markers_by_deletion() -> dict[str, AccountDeletion]:
    with fence.lifted():
        async with database.SessionLocal() as db:
            markers = {row.deletion_id: row for row in await repository.all_markers(db)}
            await db.commit()
    return markers


def superseded(entries: dict[str, Entry], markers: dict) -> list[Entry]:
    """Open intents whose account a later request got accepted for deletion: closing them loses nothing."""
    accepted: dict[str, list[datetime]] = {}
    for entry in entries.values():
        if entry.state in ("accepted", "completed"):
            accepted.setdefault(entry.account_id, []).append(as_utc(entry.first_at))
    return [entry for entry in entries.values()
            if entry.state == "intent" and entry.deletion_id not in markers
            and any(at >= as_utc(entry.first_at) for at in accepted.get(entry.account_id, ()))]


def unresolved(entries: dict[str, Entry], markers: dict) -> list[Entry]:
    """Open intents without a marker, older than ACCOUNT_DELETION_INTENT_MINUTES, that nothing will close."""
    stale = utcnow() - timedelta(minutes=settings.account_deletion_intent_minutes)
    closing = set(_unclosed) | {entry.deletion_id for entry in superseded(entries, markers)}
    return [entry for entry in entries.values()
            if entry.state == "intent" and entry.deletion_id not in markers and entry.deletion_id not in closing
            and as_utc(entry.last_at) < stale]


def missing_from_database(entries: dict[str, Entry], markers: dict) -> list[Entry]:
    """Deletions the ledger shows as accepted, or completed within the retention period, that the database
    has no marker for. The database was restored from a backup older than them, or a marker was removed by
    hand. Completed ones past retention are skipped: their markers are pruned first."""
    horizon = utcnow() - retention()
    return [entry for entry in entries.values() if entry.deletion_id not in markers and (
        entry.state == "accepted" or (entry.state == "completed" and (
            entry.completed_at is None or as_utc(entry.completed_at) >= horizon)))]


async def database_behind() -> int:
    """How many deletions the ledger has that the database doesn't (missing_from_database). Startup refuses
    to serve while there are any. Raises LedgerUnavailable or LedgerCorrupt if the ledger can't be read."""
    book = ledger()
    if book is None:
        return 0
    entries = await book.entries()
    return len(missing_from_database(entries, await markers_by_deletion()))


async def pending_count() -> int:
    from sqlalchemy import func, select
    async with database.SessionLocal() as db:
        count = await db.scalar(select(func.count()).select_from(AccountDeletion)
                                .where(AccountDeletion.status == "pending"))
        await db.commit()
    return count or 0


async def prune() -> int:
    """Forget completed deletions older than the backup horizon plus the margin, in the database and then the
    ledger, and aborted intents as old. The number of markers removed."""
    before = utcnow() - retention()
    with fence.lifted():
        async with database.SessionLocal() as db:
            removed = await repository.prune_completed(db, before)
            await db.commit()
    book = ledger()
    if book is None or not guard.verified:
        return len(removed)
    try:
        # Never past the database's watermark, and only lines older than the retention period: any backup the
        # database could be restored from still finds its watermark in the ledger (docs/DEPLOYMENT.md).
        dropped = await book.compact(
            lambda entry: not (entry.state in ("completed", "aborted") and as_utc(entry.last_at) < before),
            watermark_seq=guard.committed_seq() or 0, older_than=before, min_lines=settings.ledger_compact_min_lines)
        if dropped:
            log_event(logger, "account_deletion_ledger_compacted", lines=dropped)
            await guard.appended()
    except (LedgerUnavailable, LedgerCorrupt):
        log_event(logger, "account_deletion_ledger_unavailable", level=logging.ERROR)
    if removed:
        log_event(logger, "account_deletions_forgotten", markers=len(removed))
    return len(removed)
