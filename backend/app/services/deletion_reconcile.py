"""Reconciling account deletions after a database restore (docs/SETTINGS_PRIVACY.md#restoring-a-backup).

A restored database has forgotten every deletion accepted after its backup was taken, and may hold the
sessions, rows and checkpoints those deletions removed. With the backend stopped, `reconcile`:

1. revokes every sign-in session, since the backup's sessions may include ones that ended since;
2. reads the ledger (and any extra copies) and, for every deletion it shows as accepted or completed within
   the retention period, sets the account's marker to pending from the `erase` stage, so every stage runs
   again: rows and checkpoints the restore brought back are removed and Supabase is checked again;
3. quarantines each intent the ledger can't settle (no acceptance, no abort) whose account has no marker
   and no accepted deletion: the account is fenced, never deleted, until an operator runs `confirm` or
   `release`;
4. records in the ledger any deletion the database knows and the ledger doesn't, and runs it again from
   `accept`, so nothing of it is erased before the ledger has it;
5. runs the deletions to the end here, then checks each account again: no rows in any table, no
   checkpoints, Supabase confirmed. Only then is it safe to start the backend.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from uuid import uuid4

from sqlalchemy import delete

from app.core.logging import log_event
from app.db import fence, session as database
from app.db.models import AccountDeletion, AuthSession, utcnow
from app.graph import checkpoint_store as store
from app.repositories import account_deletion as repository
from app.services import account_deletion as deletion
from app.services import sessions
from app.services.deletion_ledger import STRENGTH, Entry, Ledger, LedgerCorrupt, fold, read_v1

logger = logging.getLogger(__name__)


@dataclass
class Report:
    sessions_revoked: int = 0
    rerun: list[str] = field(default_factory=list)          # deletion IDs set to run again
    quarantined: list[str] = field(default_factory=list)
    recorded: list[str] = field(default_factory=list)       # markers the ledger didn't know
    incomplete: list[str] = field(default_factory=list)     # deletion IDs not verified at the end
    verified: list[str] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        if self.incomplete:
            return 3
        if self.quarantined:
            return 2
        return 0


def copy_entries(copy: Ledger) -> dict[str, Entry]:
    """What a copy of the ledger knows: a v2 copy (any compaction point) or an older v1 one."""
    try:
        return copy.entries_sync()
    except LedgerCorrupt as problem:
        if problem.reason != "ledger_header":
            raise
        return fold(read_v1(copy.read_sync()[0]))


def merged(primary: Ledger, copies: list[Ledger]) -> tuple[dict[str, Entry], list[dict]]:
    """Every deletion any ledger copy knows, and the events to write back to the primary where a copy knows a
    deletion, or a stronger state of one, that the primary doesn't."""
    own = primary.entries_sync()
    merged_entries, missing = dict(own), []
    for copy in copies:
        for deletion_id, entry in copy_entries(copy).items():
            known = merged_entries.get(deletion_id)
            if known is not None and known.account_id != entry.account_id:
                raise LedgerCorrupt("ledger_corrupt", "a copy names another account for a deletion")
            if known is None or STRENGTH[entry.state] > STRENGTH[known.state]:
                at = entry.completed_at if entry.state == "completed" and entry.completed_at else entry.last_at
                missing.append({"event": entry.state, "deletion": deletion_id, "account": entry.account_id,
                                "at": at.isoformat(), "status": entry.status_hash})
                merged_entries[deletion_id] = entry if known is None else Entry(
                    deletion_id, entry.account_id, entry.state, known.status_hash or entry.status_hash,
                    min(known.first_at, entry.first_at), max(known.last_at, entry.last_at),
                    known.completed_at or entry.completed_at)
    return merged_entries, missing


async def reconcile(saver, primary: Ledger, copies: list[Ledger] = (), *, run: bool = True,
                    rounds: int = 20) -> Report:
    report = Report()
    entries, missing = merged(primary, list(copies))
    for record in missing:
        await deletion.record(primary, record["event"], record["deletion"], record["account"],
                             datetime.fromisoformat(record["at"]), record.get("status"))
    horizon = utcnow() - deletion.retention()
    with fence.lifted():
        async with database.SessionLocal() as db:
            result = await db.execute(delete(AuthSession).execution_options(synchronize_session=False))
            report.sessions_revoked = result.rowcount or 0
            markers = {row.user_id: row for row in await repository.all_markers(db)}
            by_deletion = {row.deletion_id: row for row in markers.values()}
            now = utcnow()
            for entry in entries.values():
                if entry.state not in ("accepted", "completed"):
                    continue
                if entry.state == "completed" and entry.completed_at is not None \
                        and deletion.as_utc(entry.completed_at) < horizon:
                    continue
                row = markers.get(entry.account_id)
                if row is None:
                    row = AccountDeletion(user_id=entry.account_id, deletion_id=entry.deletion_id,
                                          status_token_hash=entry.status_hash or uuid4().hex + uuid4().hex,
                                          requested_at=entry.first_at, attempts=0)
                    db.add(row)
                    markers[entry.account_id] = row
                rerun(row, now)
                # A marker the restore kept may carry a later deletion's ID: that is the one that runs.
                if row.deletion_id not in report.rerun:
                    report.rerun.append(row.deletion_id)
            # Then intents, so one whose account another accepted deletion covers isn't quarantined.
            for entry in entries.values():
                if entry.state == "intent" and entry.deletion_id not in by_deletion \
                        and entry.account_id not in markers:
                    row = AccountDeletion(user_id=entry.account_id, deletion_id=entry.deletion_id,
                                          status="quarantined", stage="accept", attempts=0,
                                          provider_status=provider_status(entry.account_id),
                                          status_token_hash=entry.status_hash or uuid4().hex + uuid4().hex,
                                          requested_at=entry.first_at, next_run_at=now, updated_at=now)
                    db.add(row)
                    markers[entry.account_id] = row
                    report.quarantined.append(entry.deletion_id)
            for row in markers.values():
                # Quarantined by an earlier run and not settled since: still waiting for an operator.
                if row.status == "quarantined" and row.deletion_id not in report.quarantined:
                    report.quarantined.append(row.deletion_id)
                if row.status in ("pending", "completed") and row.deletion_id not in entries:
                    report.recorded.append(row.deletion_id)
                    if row.deletion_id not in report.rerun:
                        # From `accept`: the ledger records it (below, and again by the worker if that
                        # fails) before anything is erased.
                        rerun(row, now, stage="accept")
                        report.rerun.append(row.deletion_id)
            await db.commit()
    for deletion_id in report.recorded:
        row = next(r for r in markers.values() if r.deletion_id == deletion_id)
        await deletion.record(primary, "accepted", deletion_id, row.user_id, utcnow(), row.status_token_hash)
    log_event(logger, "account_deletions_reconciled", sessions=report.sessions_revoked, rerun=len(report.rerun),
              quarantined=len(report.quarantined), recorded=len(report.recorded))
    if run:
        await finish(saver, report, rounds)
    return report


def provider_status(user_id: str) -> str:
    return "pending" if sessions.provider_user_id(user_id) else "not_applicable"


def rerun(row: AccountDeletion, now: datetime, stage: str = "erase") -> None:
    row.status, row.stage, row.completed_at = "pending", stage, None
    row.provider_status = provider_status(row.user_id)
    row.claim_id, row.claimed_until, row.next_run_at, row.updated_at = None, None, now, now
    row.last_error = None


async def finish(saver, report: Report, rounds: int) -> None:
    """Run the deletions here, ignoring backoff, then verify every one that was set to run again."""
    worker = deletion.DeletionWorker(saver)
    for _ in range(rounds):
        with fence.lifted():
            async with database.SessionLocal() as db:
                markers = {row.deletion_id: row for row in await repository.all_markers(db)}
                for deletion_id in report.rerun:
                    row = markers.get(deletion_id)
                    if row is not None and row.status == "pending":
                        row.next_run_at = utcnow()
                await db.commit()
        await worker.tick()
        if not await still_pending(report.rerun):
            break
    for deletion_id in report.rerun:
        if await verified(saver, deletion_id):
            report.verified.append(deletion_id)
        else:
            report.incomplete.append(deletion_id)


async def still_pending(deletion_ids: list[str]) -> bool:
    with fence.lifted():
        async with database.SessionLocal() as db:
            rows = [row for row in await repository.all_markers(db) if row.deletion_id in set(deletion_ids)]
            await db.commit()
    return any(row.status == "pending" for row in rows)


async def verified(saver, deletion_id: str) -> bool:
    """Completed, nothing left in any table or the checkpoint store, Supabase confirmed by the worker."""
    with fence.lifted():
        async with database.SessionLocal() as db:
            row = next((r for r in await repository.all_markers(db) if r.deletion_id == deletion_id), None)
            left = await repository.remaining(db, row.user_id) if row else {}
            await db.commit()
    if row is None or row.status != "completed" or left:
        return False
    if row.provider_status not in ("deleted", "absent", "not_applicable"):
        return False
    return await store.count_prefix(saver, f"{row.user_id}:") == 0


# --- Quarantine ----------------------------------------------------------------------------------------------

async def quarantined() -> list[AccountDeletion]:
    with fence.lifted():
        async with database.SessionLocal() as db:
            rows = [row for row in await repository.all_markers(db) if row.status == "quarantined"]
            await db.commit()
    return rows


async def settle(primary: Ledger, deletion_id: str, decision: str) -> bool:
    """`confirm`: the deletion goes ahead (the worker records its acceptance first). `release`: the account
    is unfenced and the intent closed in the ledger, as is an open intent with no marker. False if no
    quarantined deletion or open intent has that ID."""
    if decision not in ("confirm", "release"):
        raise ValueError(decision)
    with fence.lifted():
        async with database.SessionLocal() as db:
            markers = await repository.all_markers(db)
            await db.commit()
            row = next((r for r in markers if r.deletion_id == deletion_id and r.status == "quarantined"), None)
            if row is None:
                if decision == "release" and all(r.deletion_id != deletion_id for r in markers):
                    return await release_intent(primary, deletion_id)
                return False
            if decision == "confirm":
                row.status, row.stage, row.next_run_at, row.updated_at = "pending", "accept", utcnow(), utcnow()
            else:
                # The ledger first: if it can't be written, the account stays fenced.
                await deletion.record(primary, "aborted", deletion_id, row.user_id, utcnow())
                await db.delete(row)
            await db.commit()
    log_event(logger, "account_deletion_quarantine_settled", decision=decision)
    return True


async def release_intent(primary: Ledger, deletion_id: str) -> bool:
    """Close an intent left open with no marker, outside a restore, once the operator has made sure its
    account wasn't deleted (the account still signs in, and its rows are there)."""
    entry = (await primary.entries()).get(deletion_id)
    if entry is None or entry.state != "intent":
        return False
    await deletion.record(primary, "aborted", deletion_id, entry.account_id, utcnow())
    log_event(logger, "account_deletion_intent_released")
    return True


async def open_intents(primary: Ledger) -> list[Entry]:
    entries = await primary.entries()
    return deletion.unresolved(entries, await deletion.markers_by_deletion())


async def repository_markers() -> list[AccountDeletion]:
    with fence.lifted():
        async with database.SessionLocal() as db:
            rows = await repository.all_markers(db)
            await db.commit()
    return rows
