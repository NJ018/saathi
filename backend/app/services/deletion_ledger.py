"""The account-deletion ledger (docs/SETTINGS_PRIVACY.md#deletion-ledger).

A database restored from a backup forgets every deletion made after that backup was taken. The ledger is a
small append-only file kept outside the database's backup and restore boundary, so the deletions can be
found and made again before anyone uses the restored database (`python -m app.accounts reconcile`).

Each line is one event for one deletion, as JSON with a checksum, written with a single `write` and
`fsync`ed before the caller goes on:

* `intent`: written before the database transaction that accepts a deletion. On its own it proves nothing:
  that transaction may have failed. Never acted on by itself.
* `accepted`: written once the database holds the deletion's marker (right after it commits, or by the
  worker, which writes it before erasing anything).
* `aborted`: the database never accepted the intent (the transaction failed before committing, or the
  worker found no marker long after the intent), or an operator released a quarantined account.
* `completed`: every stage finished and was verified.

A deletion's state is its strongest event: completed, then accepted, then aborted, then intent. Lines hold
the account ID, the deletion's ID, times and the SHA-256 of the status token, never an email, a message or
anything the account wrote. A torn last line (a crash during a write that was never acknowledged) is
ignored; any other unreadable line stops everything that reads the ledger until an operator looks at it.

The file must be on a persistent, access-restricted volume of the one host that runs the backend (appends
and compaction are serialised with `flock` on `<path>.lock`), owned by the backend's user with mode 0600,
and backed up separately from the database.
"""
from __future__ import annotations

import asyncio
import fcntl
import hashlib
import json
import os
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.core.errors import AppError

EVENTS = ("intent", "accepted", "aborted", "completed")
STRENGTH = {"intent": 0, "aborted": 1, "accepted": 2, "completed": 3}
VERSION = 1


class LedgerUnavailable(AppError):
    status_code = 503
    code = "deletion_unavailable"
    detail = "Account deletion is unavailable right now. Nothing was changed. Try again later."


class LedgerCorrupt(RuntimeError):
    """A line in the middle of the ledger can't be read. Nothing acts on the ledger until an operator checks."""


@dataclass(frozen=True)
class Entry:
    """One deletion, folded from its events."""
    deletion_id: str
    account_id: str
    state: str
    status_hash: str | None
    first_at: datetime
    last_at: datetime
    completed_at: datetime | None


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def _checksum(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()[:16]


def encode(event: str, deletion_id: str, account_id: str, at: datetime, status_hash: str | None = None) -> bytes:
    if event not in EVENTS:
        raise ValueError(f"unknown ledger event {event!r}")
    record = {"v": VERSION, "event": event, "deletion": deletion_id, "account": account_id, "at": _stamp(at)}
    if status_hash:
        record["status"] = status_hash
    body = json.dumps(record, separators=(",", ":"), sort_keys=True)
    return f'{body}\t{_checksum(body)}\n'.encode()


def decode(line: str) -> dict | None:
    body, _, checksum = line.rstrip("\n").rpartition("\t")
    if not body or _checksum(body) != checksum:
        return None
    try:
        record = json.loads(body)
    except ValueError:
        return None
    if record.get("event") not in EVENTS or not record.get("deletion") or not record.get("account"):
        return None
    return record


def fold(records: list[dict]) -> dict[str, Entry]:
    entries: dict[str, Entry] = {}
    for record in records:
        at = datetime.fromisoformat(record["at"])
        deletion_id, event = record["deletion"], record["event"]
        known = entries.get(deletion_id)
        if known is None:
            entries[deletion_id] = Entry(deletion_id, record["account"], event, record.get("status"), at, at,
                                         at if event == "completed" else None)
            continue
        if known.account_id != record["account"]:
            raise LedgerCorrupt("a deletion ID appears for two accounts")
        state = event if STRENGTH[event] > STRENGTH[known.state] else known.state
        entries[deletion_id] = Entry(deletion_id, known.account_id, state, known.status_hash or record.get("status"),
                                     min(known.first_at, at), max(known.last_at, at),
                                     known.completed_at or (at if event == "completed" else None))
    return entries


class Ledger:
    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        self.lock_path = self.path.with_name(self.path.name + ".lock")

    # --- Checks ------------------------------------------------------------------------------------------

    def check(self) -> None:
        """The ledger is usable: an absolute path in an existing directory only this user can write, and a
        regular file (created if missing) that only this user can read or write. Ends with a durable write
        test of the lock file. Raises LedgerUnavailable with no detail of the path."""
        try:
            if not self.path.is_absolute():
                raise OSError("relative")
            folder = self.path.parent
            info = folder.stat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
                raise OSError("folder")
            with self._locked():
                fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
                try:
                    self._check_fd(fd)
                    os.fsync(fd)
                finally:
                    os.close(fd)
                self._sync_folder()
        except (OSError, LedgerUnavailable):
            raise LedgerUnavailable() from None

    @staticmethod
    def _check_fd(fd: int) -> None:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise OSError("file")

    @staticmethod
    def _drop_torn_tail(fd: int) -> None:
        """A crash during an append can leave part of a line, never acknowledged, at the end. Cut it off so
        the next line doesn't run into it."""
        size = os.fstat(fd).st_size
        if size == 0 or os.pread(fd, 1, size - 1) == b"\n":
            return
        end, step = size, 4096
        while end > 0:
            start = max(0, end - step)
            chunk = os.pread(fd, end - start, start)
            newline = chunk.rfind(b"\n")
            if newline >= 0:
                os.ftruncate(fd, start + newline + 1)
                os.fsync(fd)
                return
            end = start
        os.ftruncate(fd, 0)
        os.fsync(fd)

    def _sync_folder(self) -> None:
        fd = os.open(self.path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    @contextmanager
    def _locked(self):
        fd = os.open(self.lock_path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            self._check_fd(fd)
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)                # closing releases the lock

    # --- Writing -----------------------------------------------------------------------------------------

    def append_sync(self, event: str, deletion_id: str, account_id: str, at: datetime,
                    status_hash: str | None = None) -> None:
        line = encode(event, deletion_id, account_id, at, status_hash)
        try:
            with self._locked():
                created = not self.path.exists()
                fd = os.open(self.path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
                try:
                    self._check_fd(fd)
                    self._drop_torn_tail(fd)
                    if os.write(fd, line) != len(line):
                        raise OSError("short write")
                    os.fsync(fd)
                finally:
                    os.close(fd)
                if created:
                    self._sync_folder()
        except OSError:
            raise LedgerUnavailable() from None

    async def append(self, event: str, deletion_id: str, account_id: str, at: datetime,
                     status_hash: str | None = None) -> None:
        await asyncio.to_thread(self.append_sync, event, deletion_id, account_id, at, status_hash)

    # --- Reading -----------------------------------------------------------------------------------------

    def records_sync(self) -> list[dict]:
        try:
            with self._locked():
                return self._read()
        except OSError:
            raise LedgerUnavailable() from None

    def _read(self) -> list[dict]:
        if not self.path.exists():
            return []
        fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            self._check_fd(fd)
            with os.fdopen(fd, "r", encoding="utf-8", closefd=False) as handle:
                lines = handle.read().split("\n")
        finally:
            os.close(fd)
        records = []
        last = len(lines) - 1
        for index, line in enumerate(lines):
            if not line:
                continue
            record = decode(line)
            if record is None:
                if index == last:           # torn final write: never acknowledged
                    continue
                raise LedgerCorrupt(f"ledger line {index + 1} can't be read")
            records.append(record)
        return records

    def entries_sync(self) -> dict[str, Entry]:
        return fold(self.records_sync())

    async def entries(self) -> dict[str, Entry]:
        return await asyncio.to_thread(self.entries_sync)

    # --- Compaction --------------------------------------------------------------------------------------

    def compact_sync(self, keep) -> int:
        """Rewrite the ledger keeping only the events of deletions for which `keep(entry)` is true. Atomic:
        a new file is written and synced, then renamed over the old one. The number of deletions dropped."""
        try:
            with self._locked():
                records = self._read()
                entries = fold(records)
                dropped = {deletion_id for deletion_id, entry in entries.items() if not keep(entry)}
                if not dropped:
                    return 0
                temporary = self.path.with_name(self.path.name + ".compact")
                kept = b"".join(encode(record["event"], record["deletion"], record["account"],
                                       datetime.fromisoformat(record["at"]), record.get("status"))
                                for record in records if record["deletion"] not in dropped)
                fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
                try:
                    written = 0
                    while written < len(kept):
                        count = os.write(fd, kept[written:])
                        if count <= 0:
                            raise OSError("short write")
                        written += count
                    os.fsync(fd)
                    # Only a complete copy replaces the ledger: a short one would lose events for good.
                    if os.fstat(fd).st_size != len(kept):
                        raise OSError("short write")
                finally:
                    os.close(fd)
                os.replace(temporary, self.path)
                self._sync_folder()
                return len(dropped)
        except OSError:
            raise LedgerUnavailable() from None

    async def compact(self, keep) -> int:
        return await asyncio.to_thread(self.compact_sync, keep)
