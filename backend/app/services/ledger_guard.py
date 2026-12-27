"""Keeping a protected deployment's deletion ledger verified, at startup and while serving
(docs/DEPLOYMENT.md#the-deletion-ledger).

A deployment is **protected** when any of these holds, and then the ledger can't be skipped:

1. the database is bound to a ledger (`deployment_ledger`, written by `python -m app.accounts ledger init`);
2. `SAATHI_ENVIRONMENT` is `staging` or `production` (the production image's default);
3. the database holds any account deletion record.

Removing the ledger path, switching deletion off, removing the Supabase key, setting the environment to
`development` or turning the mount requirement off changes none of these once the database is bound: the
binding says where the ledger is, which ledger it must be, and whether it must be on a mounted volume.

At startup a protected deployment refuses to serve (`LedgerRefused`, with a reason code) unless the ledger is
where the binding says, on a mounted volume if required, with a matching marker and private permissions, whole
and in chain, the same ledger as the binding, not behind or beside the database's watermark, and not holding
accepted deletions the database has forgotten (a restored backup: reconcile first).

While serving, `recheck` reads only what was appended since the last check (all of it again if the file was
replaced or shrank), and checks the binding and the place again. Any failure is final for the process: the
guard marks itself failed, readiness fails, and the request gate (app.core.middleware) refuses every request
but the health checks until an operator fixes the ledger and restarts the backend.

The watermark (`head_seq`, `head_hash`) only moves forward: by one conditional update on the previous value,
and only to a line the ledger shows follows it. A crash between an append and the update leaves the database
behind the ledger, which is normal and caught up on the next check.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field

from sqlalchemy import func, select, update

from app.config import settings
from app.core.logging import log_event
from app.db import fence, session as database
from app.db.models import AccountDeletion, DeploymentLedger, utcnow
from app.services.deletion_ledger import (Ledger, LedgerCorrupt, LedgerUnavailable, Parsed, Placement, parse,
                                          parse_after, verify)

logger = logging.getLogger(__name__)

DEFAULT_LEDGER_PATH = "/var/lib/saathi/ledger/deletions.log"
PROTECTED_ENVIRONMENTS = ("staging", "production")


class LedgerRefused(RuntimeError):
    """The deletion ledger of a protected deployment can't be verified. `reason` is a short code, safe to log."""

    HELP = {
        "database_behind_ledger": "The database has no record of {count} account deletion(s) the ledger has accepted, so "
                                  "it was probably restored from a backup. With every backend stopped, run "
                                  "`python -m app.accounts reconcile --backend-stopped` (docs/SETTINGS_PRIVACY.md#restoring-a-backup).",
        "ledger_unbound": "A ledger exists but this database isn't bound to it (restored from before `ledger init`, or "
                          "the wrong database). Reconcile, then run `python -m app.accounts ledger bind --backend-stopped`.",
        "ledger_not_initialised": "This deployment needs a deletion ledger. Run "
                                  "`python -m app.accounts ledger init --deployment NAME --backend-stopped`.",
    }

    def __init__(self, reason: str, count: int | None = None):
        self.reason, self.count = reason, count
        hint = self.HELP.get(reason, "Run `python -m app.accounts ledger check` for details (docs/DEPLOYMENT.md#troubleshooting).")
        super().__init__(f"The deletion ledger can't be verified ({reason}). {hint.format(count=count or 'some')}")


@dataclass(frozen=True)
class Binding:
    deployment_id: str
    ledger_id: str
    ledger_path: str
    requires_mount: bool
    head_seq: int
    head_hash: str

    @classmethod
    def of(cls, row: DeploymentLedger) -> "Binding":
        return cls(row.deployment_id, row.ledger_id, row.ledger_path, row.requires_mount, row.head_seq, row.head_hash)


async def load_binding() -> Binding | None:
    with fence.lifted():
        async with database.SessionLocal() as db:
            row = await db.get(DeploymentLedger, 1)
            binding = Binding.of(row) if row is not None else None
            await db.commit()
    return binding


async def protection(binding: Binding | None) -> list[str]:
    """Why this deployment's ledger can't be skipped (empty when it can)."""
    reasons = []
    if binding is not None:
        reasons.append("binding")
    if settings.saathi_environment in PROTECTED_ENVIRONMENTS:
        reasons.append("environment")
    with fence.lifted():
        async with database.SessionLocal() as db:
            records = await db.scalar(select(func.count()).select_from(AccountDeletion))
            await db.commit()
    if records:
        reasons.append("deletion_records")
    return reasons


def configured_path(binding: Binding | None) -> str | None:
    """Where the ledger is. A binding decides; a configured path that disagrees with it is refused."""
    configured = settings.account_deletion_ledger_path
    if binding is not None:
        if configured and os.path.abspath(configured) != binding.ledger_path:
            raise LedgerRefused("ledger_path_changed")
        return binding.ledger_path
    if configured:
        return os.path.abspath(configured)
    return DEFAULT_LEDGER_PATH if settings.saathi_environment in PROTECTED_ENVIRONMENTS else None


@dataclass
class Seen:
    """What the last verification read, so the next one reads only what was appended."""
    device: int
    inode: int
    end: int
    head: tuple[int, str]
    base: tuple[int, str]
    hashes: dict[int, str] = field(default_factory=dict)


def seen_from(parsed: Parsed, info: os.stat_result) -> Seen:
    """`head` is the last newline-terminated line: the watermark never moves onto a line still missing its newline."""
    head = (parsed.lines[-1].seq, parsed.lines[-1].hash) if parsed.lines else parsed.base
    return Seen(info.st_dev, info.st_ino, parsed.complete_end, head, parsed.base,
                {line.seq: line.hash for line in parsed.lines})


def check_watermark(seen: Seen, binding: "Binding", unterminated=None) -> None:
    """The database's watermark must be a line the ledger has (or its anchor), with the same hash."""
    known = dict(seen.hashes)
    if unterminated is not None:
        known[unterminated.seq] = unterminated.hash
    if binding.head_seq < seen.base[0]:
        raise LedgerCorrupt("database_older_than_ledger", "the watermark is older than the compaction point")
    recorded = seen.base[1] if binding.head_seq == seen.base[0] else known.get(binding.head_seq)
    if recorded is None:
        raise LedgerCorrupt("ledger_truncated", "the ledger ends before the line the database recorded")
    if recorded != binding.head_hash:
        raise LedgerCorrupt("ledger_diverged", "the line the database recorded has a different hash")


class LedgerGuard:
    def __init__(self):
        self.state = "unchecked"        # unchecked | unprotected | verified | failed
        self.reason: str | None = None
        self.ledger: Ledger | None = None
        self.binding: Binding | None = None
        self.seen: Seen | None = None
        self.checked_at = 0.0
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None

    # --- State -----------------------------------------------------------------------------------------------

    @property
    def verified(self) -> bool:
        return self.state == "verified"

    @property
    def failed(self) -> bool:
        return self.state == "failed"

    @property
    def protected(self) -> bool:
        return self.state in ("verified", "failed")

    def committed_seq(self) -> int | None:
        """The last sequence number the database has recorded: an append never writes over anything up to it."""
        return self.binding.head_seq if self.binding is not None else None

    def fail(self, reason: str) -> None:
        """Integrity can't be established: final for this process. Readiness fails and the gate stops serving."""
        if self.state != "failed":
            log_event(logger, "deletion_ledger_refused", level=logging.CRITICAL, reason=reason)
        self.state, self.reason = "failed", reason

    _fail = fail

    def reset(self) -> None:
        """For tests and the operator commands: forget everything (and stop the periodic check)."""
        if self._task is not None and not self._task.done():
            try:
                self._task.cancel()
            except RuntimeError:          # its event loop has already closed
                pass
        self.__init__()

    # --- Startup ---------------------------------------------------------------------------------------------

    async def startup(self, *, database_check: bool = True) -> None:
        """Verify a protected deployment's ledger, or note that nothing is protected. Raises LedgerRefused.
        `database_check=False` (the operator commands) skips the restored-database check reconcile fixes."""
        binding = await load_binding()
        reasons = await protection(binding)
        try:
            path = configured_path(binding)
        except LedgerRefused as refused:
            self._fail(refused.reason)
            raise
        if not reasons:
            self.state, self.reason = "unprotected", None
            self.ledger, self.binding = (Ledger(path) if path else None), None
            return
        try:
            if binding is None:
                exists = path is not None and (os.path.lexists(path))
                raise LedgerRefused("ledger_unbound" if exists else "ledger_not_initialised")
            await self._verify_full(binding)
            if database_check:
                await self._database_not_behind()
        except LedgerRefused as refused:
            self._fail(refused.reason)
            raise
        except (LedgerCorrupt, LedgerUnavailable) as problem:
            self._fail(problem.reason)
            raise LedgerRefused(problem.reason) from None
        self.state, self.reason = "verified", None
        self.checked_at = time.monotonic()
        log_event(logger, "deletion_ledger_verified", head=self.seen.head[0], watermark=binding.head_seq,
                  protected_by=",".join(reasons))
        await self.advance_to_head()

    async def operator_attach(self) -> None:
        """For the operator commands, with the backend stopped. A bound ledger is verified as at startup, without the
        restored-database check that `reconcile` exists to fix. An unbound one (a database restored from before
        `ledger init`) has its place and its chain checked; the watermark is left alone until `ledger bind`."""
        binding = await load_binding()
        if binding is not None:
            try:
                await self._verify_full(binding)
            except (LedgerCorrupt, LedgerUnavailable) as problem:
                self.fail(problem.reason)
                raise LedgerRefused(problem.reason) from None
            self.state, self.reason = "verified", None
            return
        path = configured_path(None)
        if path is None:
            raise LedgerRefused("ledger_not_initialised")
        ledger = Ledger(path)
        try:
            await asyncio.to_thread(ledger.check_place, Placement(require_mount=False))
            parsed = parse((await asyncio.to_thread(ledger.read_sync))[0])
        except (LedgerCorrupt, LedgerUnavailable) as problem:
            raise LedgerRefused(problem.reason) from None
        self.ledger, self.binding, self.state = ledger, None, "operator"
        log_event(logger, "deletion_ledger_attached_unbound", head=parsed.head[0])

    async def _verify_full(self, binding: Binding) -> None:
        ledger = Ledger(binding.ledger_path)
        placement = Placement(require_mount=binding.requires_mount, ledger_id=binding.ledger_id)
        await asyncio.to_thread(ledger.check_place, placement)
        data, info = await asyncio.to_thread(ledger.read_sync)
        parsed = parse(data)
        verify(parsed, ledger_id=binding.ledger_id, deployment_id=binding.deployment_id,
               watermark=(binding.head_seq, binding.head_hash))
        self.ledger, self.binding, self.seen = ledger, binding, seen_from(parsed, info)

    async def _database_not_behind(self) -> None:
        from app.services.account_deletion import markers_by_deletion, missing_from_database
        entries = await self.ledger.entries()
        if missing := missing_from_database(entries, await markers_by_deletion()):
            raise LedgerRefused("database_behind_ledger", len(missing))

    # --- While serving ---------------------------------------------------------------------------------------

    async def recheck(self) -> bool:
        """Verify again, cheaply. True if still verified (or unprotected). Any failure is final for the process."""
        if self.state != "verified":
            return self.state == "unprotected"
        async with self._lock:
            try:
                binding = await load_binding()
                if binding is None:
                    raise LedgerRefused("binding_removed")
                if binding.ledger_id != self.binding.ledger_id or binding.ledger_path != self.binding.ledger_path:
                    raise LedgerRefused("binding_changed")
                # The watermark only ever moves forward. Lower than this process has seen means the database was
                # restored (or changed) under a running backend, which may have brought deleted accounts back.
                if binding.head_seq < self.binding.head_seq:
                    raise LedgerRefused("database_watermark_regressed")
                await asyncio.to_thread(self._recheck_file, binding)
                self.binding = binding
            except LedgerRefused as refused:
                self._fail(refused.reason)
                return False
            except (LedgerCorrupt, LedgerUnavailable) as problem:
                self._fail(problem.reason)
                return False
            except Exception as error:      # the database can't be read: not a ledger failure, but not verified
                log_event(logger, "deletion_ledger_check_deferred", level=logging.WARNING, reason=type(error).__name__)
                return True
            self.checked_at = time.monotonic()
            return True

    def _recheck_file(self, binding: Binding) -> None:
        ledger, seen = self.ledger, self.seen
        ledger.check_place(Placement(require_mount=binding.requires_mount, ledger_id=binding.ledger_id))
        try:
            info = os.lstat(ledger.path)
        except FileNotFoundError:
            raise LedgerCorrupt("ledger_missing", "the ledger file disappeared") from None
        if (info.st_dev, info.st_ino) != (seen.device, seen.inode) or info.st_size < seen.end:
            data, info = ledger.read_sync()       # replaced (compaction) or shrank: verify all of it
            parsed = parse(data)
            verify(parsed, ledger_id=binding.ledger_id, deployment_id=binding.deployment_id,
                   watermark=(binding.head_seq, binding.head_hash))
            self.seen = seen_from(parsed, info)
            return
        data, _ = ledger.read_sync()
        lines, end, unterminated, _torn = parse_after(data[seen.end:], seen.end, seen.head)
        for line in lines:
            seen.hashes[line.seq] = line.hash
        if lines:
            seen.head, seen.end = (lines[-1].seq, lines[-1].hash), end
        check_watermark(seen, binding, unterminated)

    async def appended(self) -> None:
        """After a durable append by this process: read it and move the watermark to it. Best effort: a failure here
        is caught up by the periodic check."""
        if self.state != "verified":
            return
        try:
            if await self.recheck():
                await self.advance_to_head()
        except Exception as error:
            log_event(logger, "deletion_ledger_watermark_deferred", level=logging.WARNING, reason=type(error).__name__)

    async def advance_to_head(self) -> None:
        """Move the database's watermark to the ledger's last whole line, never backwards and never onto a line the
        ledger doesn't show following the watermark."""
        if self.state != "verified" or self.seen is None:
            return
        target = self.seen.head
        for _ in range(3):
            with fence.lifted():
                async with database.SessionLocal() as db:
                    row = await db.get(DeploymentLedger, 1)
                    if row is None:
                        self._fail("binding_removed")
                        return
                    current = (row.head_seq, row.head_hash)
                    if current[0] >= target[0]:
                        if current[0] == target[0] and current[1] != target[1]:
                            self._fail("ledger_diverged")
                        await db.commit()
                        return
                    known = self.seen.base[1] if current[0] == self.seen.base[0] else self.seen.hashes.get(current[0])
                    if known != current[1]:
                        self._fail("ledger_diverged" if known is not None else "database_older_than_ledger")
                        await db.commit()
                        return
                    result = await db.execute(update(DeploymentLedger).where(
                        DeploymentLedger.id == 1, DeploymentLedger.ledger_id == self.binding.ledger_id,
                        DeploymentLedger.head_seq == current[0], DeploymentLedger.head_hash == current[1],
                    ).values(head_seq=target[0], head_hash=target[1], updated_at=utcnow())
                        .execution_options(synchronize_session=False))
                    await db.commit()
            if result.rowcount == 1:
                self.binding = Binding(self.binding.deployment_id, self.binding.ledger_id, self.binding.ledger_path,
                                       self.binding.requires_mount, target[0], target[1])
                return
            # Another writer moved it first: read again and decide.

    # --- The periodic check ----------------------------------------------------------------------------------

    def start(self) -> None:
        if self.state == "verified" and self._task is None:
            self._task = asyncio.create_task(self._loop(), name="deletion-ledger-guard")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None

    async def _loop(self) -> None:
        while self.state == "verified":
            await asyncio.sleep(settings.ledger_check_seconds)
            if await self.recheck():
                try:
                    await self.advance_to_head()
                except Exception as error:
                    log_event(logger, "deletion_ledger_watermark_deferred", level=logging.WARNING,
                              reason=type(error).__name__)

    async def ensure_fresh(self, timeout: float = 2.0) -> bool:
        """For readiness: re-verify if the last check is older than the check interval, within `timeout`."""
        if self.state != "verified":
            return self.state == "unprotected"
        if time.monotonic() - self.checked_at <= settings.ledger_check_seconds:
            return True
        try:
            return await asyncio.wait_for(self.recheck(), timeout)
        except asyncio.TimeoutError:
            return self.verified


guard = LedgerGuard()
