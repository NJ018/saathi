"""The account-deletion ledger, format v2 (docs/DEPLOYMENT.md#the-deletion-ledger).

A database restored from a backup forgets every deletion made after that backup was taken. The ledger is a
small append-only file kept outside the database's backup and restore boundary, so those deletions can be
found and made again before anyone uses the restored database (`python -m app.accounts reconcile`).

The file is one JSON record per line, each followed by a tab and a short checksum:

* The first line is the **header**: the ledger's ID, the deployment it belongs to, when it was made, and its
  `base` anchor, the sequence number and hash the first event follows (for a new ledger, a fixed value
  derived from its ID). Only `ledger init` (or `ledger adopt`) writes a ledger; nothing creates one by itself.
* Every other line is an **event** with a `seq` one more than the line before and `prev`, the hash of that
  line (or the anchor's): a hash chain. The hash of a line is the SHA-256 of its text without the newline.
  Events are `intent`, `accepted`, `aborted` and `completed` for one deletion, and `carry`, which restates a
  deletion's state so that compaction can drop older lines without losing it.

A deletion's state is its strongest event: completed, then accepted, then aborted, then intent. Lines hold
account and deletion IDs, times and the SHA-256 of the status token, never an email or content.

The database records the last line it has seen (its watermark, app.services.ledger_guard). Verifying the
ledger against that watermark tells a demonstrably uncommitted trailing record (a crash during an append
that was never acknowledged, after the watermark) from a truncated, replaced or corrupted history, which
fails closed. A header and a chain show that the ledger is this deployment's and that nothing up to the
watermark was changed or cut short; they can't prove that nothing was ever lost (docs/DEPLOYMENT.md).

Appends and compaction are serialised with `flock` on `<path>.lock`, each write is fsynced before the caller
goes on, and compaction writes a verified copy and renames it over the ledger. The file must be on a
persistent, access-restricted volume of the one host that runs the backend, owned by the backend's user with
mode 0600, and backed up separately from the database.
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
from uuid import uuid4

from app.core.errors import AppError

VERSION = 2
EVENTS = ("intent", "accepted", "aborted", "completed")
CARRY = "carry"
STRENGTH = {"intent": 0, "aborted": 1, "accepted": 2, "completed": 3}
MARKER = ".saathi-ledger"


class LedgerUnavailable(AppError):
    """The ledger can't be written or read just now (an I/O failure, a missing file). Nothing was changed."""
    status_code = 503
    code = "deletion_unavailable"
    detail = "Account deletion is unavailable right now. Nothing was changed. Try again later."

    def __init__(self, reason: str = "ledger_unavailable"):
        super().__init__()
        self.reason = reason


class LedgerCorrupt(RuntimeError):
    """The ledger's integrity can't be established. Nothing acts on it until an operator checks.

    `reason` is a short code, safe to log: `ledger_corrupt`, `ledger_header`, `ledger_wrong_deployment`,
    `ledger_truncated`, `ledger_diverged`, `database_older_than_ledger`, `ledger_missing`, `ledger_permissions`,
    `volume_not_mounted`, `marker_mismatch` or `ledger_path_unsafe`."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


# --- Lines ---------------------------------------------------------------------------------------------------

def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def _checksum(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()[:16]


def line_text(record: dict) -> str:
    body = json.dumps(record, separators=(",", ":"), sort_keys=True)
    return f"{body}\t{_checksum(body)}"


def line_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def genesis(ledger_id: str) -> str:
    """The anchor a new ledger's first event follows."""
    return hashlib.sha256(f"saathi-ledger-genesis:{ledger_id}".encode()).hexdigest()


def decode(text: str) -> dict | None:
    """The record on one line, or None if the line isn't whole (bad checksum or JSON)."""
    body, _, checksum = text.rstrip("\n").rpartition("\t")
    if not body or _checksum(body) != checksum:
        return None
    try:
        record = json.loads(body)
    except ValueError:
        return None
    return record if isinstance(record, dict) else None


def event_record(event: str, deletion_id: str, account_id: str, at: datetime, status_hash: str | None = None,
                 **extra) -> dict:
    if event not in EVENTS and event != CARRY:
        raise ValueError(f"unknown ledger event {event!r}")
    record = {"v": VERSION, "type": "event", "event": event, "deletion": deletion_id, "account": account_id,
              "at": _stamp(at), **extra}
    if status_hash:
        record["status"] = status_hash
    return record


def _event_ok(record: dict | None) -> bool:
    if not record or record.get("type") != "event" or not record.get("deletion") or not record.get("account"):
        return False
    if not isinstance(record.get("seq"), int) or isinstance(record.get("seq"), bool) or not isinstance(record.get("at"), str):
        return False
    if record.get("event") == CARRY:
        return record.get("state") in STRENGTH and isinstance(record.get("first"), str) and isinstance(record.get("last"), str)
    return record.get("event") in EVENTS


# --- Parsing and verifying -----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Line:
    seq: int
    hash: str
    record: dict
    end: int            # byte offset just after this line (and its newline, if it has one)


@dataclass
class Parsed:
    header: dict
    lines: list[Line]
    complete_end: int           # bytes up to and including the last newline-terminated, whole line
    unterminated: Line | None   # a whole, chained last line missing only its newline
    torn: bool                  # bytes after the last whole line that don't form one
    size: int

    @property
    def base(self) -> tuple[int, str]:
        anchor = self.header["base"]
        return anchor["seq"], anchor["hash"]

    def every(self) -> list[Line]:
        return self.lines + ([self.unterminated] if self.unterminated else [])

    @property
    def head(self) -> tuple[int, str]:
        """The last whole line's (seq, hash), an unterminated one included."""
        every = self.every()
        return (every[-1].seq, every[-1].hash) if every else self.base

    def hash_at(self, seq: int) -> str | None:
        if seq == self.base[0]:
            return self.base[1]
        every = self.every()
        index = seq - self.base[0] - 1
        if 0 <= index < len(every) and every[index].seq == seq:
            return every[index].hash
        return None

    def events(self) -> list[dict]:
        return [line.record for line in self.every()]


def _header_ok(record: dict | None) -> bool:
    if not record or record.get("type") != "header" or record.get("v") != VERSION:
        return False
    base = record.get("base")
    return (isinstance(record.get("ledger"), str) and isinstance(record.get("deployment"), str)
            and isinstance(base, dict) and isinstance(base.get("seq"), int) and base["seq"] >= 0
            and isinstance(base.get("hash"), str) and len(base["hash"]) == 64)


def parse(data: bytes) -> Parsed:
    """Read a v2 ledger. Raises LedgerCorrupt if the header or any whole line is damaged or out of chain. Bytes
    after the last whole line are reported (`torn`), not judged: only the database's watermark can say whether
    they were ever recorded (verify)."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise LedgerCorrupt("ledger_corrupt", "not UTF-8") from None
    pieces = text.split("\n")
    trailing = pieces.pop()           # "" when the file ends with a newline
    if not pieces:
        raise LedgerCorrupt("ledger_header", "no header line")
    header = decode(pieces[0])
    if not _header_ok(header):
        raise LedgerCorrupt("ledger_header", "the first line isn't a v2 header")
    lines, complete_end, unterminated, torn = _events(pieces[1:], trailing, header["base"]["seq"],
                                                      header["base"]["hash"], len(pieces[0].encode()) + 1, 2)
    return Parsed(header, lines, complete_end, unterminated, torn, len(data))


def _events(pieces: list[str], trailing: str, seq: int, previous: str, offset: int, number: int):
    lines: list[Line] = []
    for piece in pieces:
        record = decode(piece)
        offset += len(piece.encode()) + 1
        if not _event_ok(record) or record["seq"] != seq + 1 or record.get("prev") != previous:
            raise LedgerCorrupt("ledger_corrupt", f"line {number} is damaged or out of chain")
        seq, previous = seq + 1, line_hash(piece)
        lines.append(Line(seq, previous, record, offset))
        number += 1
    unterminated, torn = None, False
    if trailing:
        record = decode(trailing)
        if _event_ok(record) and record["seq"] == seq + 1 and record.get("prev") == previous:
            unterminated = Line(seq + 1, line_hash(trailing), record, offset + len(trailing.encode()))
        else:
            torn = True
    return lines, offset, unterminated, torn


def parse_after(data: bytes, offset: int, head: tuple[int, str]) -> tuple[list[Line], int, Line | None, bool]:
    """The lines appended after `offset`, where the ledger's head was `head`: (lines, end of the last whole
    line, an unterminated last line or None, whether a torn tail follows). For cheap rechecks. Raises
    LedgerCorrupt if they don't continue the chain."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise LedgerCorrupt("ledger_corrupt", "not UTF-8") from None
    pieces = text.split("\n")
    trailing = pieces.pop()
    return _events(pieces, trailing, head[0], head[1], offset, 0)


def verify(parsed: Parsed, *, ledger_id: str | None = None, deployment_id: str | None = None,
           watermark: tuple[int, str] | None = None) -> tuple[int, str]:
    """Check the ledger against the database's binding: the same ledger and deployment, and neither behind nor
    beside the last line the database recorded. Returns the head. Raises LedgerCorrupt."""
    if ledger_id is not None and parsed.header["ledger"] != ledger_id:
        raise LedgerCorrupt("ledger_wrong_deployment", "the ledger's ID isn't the one this database is bound to")
    if deployment_id is not None and parsed.header["deployment"] != deployment_id:
        raise LedgerCorrupt("ledger_wrong_deployment", "the ledger belongs to another deployment")
    if watermark is not None:
        seq, digest = watermark
        if seq < parsed.base[0]:
            raise LedgerCorrupt("database_older_than_ledger",
                                "the database's watermark is older than the ledger's compaction point")
        found = parsed.hash_at(seq)
        if found is None:
            raise LedgerCorrupt("ledger_truncated", "the ledger ends before the line the database recorded")
        if found != digest:
            raise LedgerCorrupt("ledger_diverged", "the line the database recorded has a different hash")
    return parsed.head


# --- Deletions folded from events ----------------------------------------------------------------------------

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


def fold(records: list[dict]) -> dict[str, Entry]:
    entries: dict[str, Entry] = {}
    for record in records:
        event, deletion_id = record["event"], record["deletion"]
        at = datetime.fromisoformat(record["at"])
        if event == CARRY:
            state = record["state"]
            first, last = datetime.fromisoformat(record["first"]), datetime.fromisoformat(record["last"])
            completed = datetime.fromisoformat(record["completed"]) if record.get("completed") else None
        else:
            state, first, last = event, at, at
            completed = at if event == "completed" else None
        known = entries.get(deletion_id)
        if known is None:
            entries[deletion_id] = Entry(deletion_id, record["account"], state, record.get("status"), first, last, completed)
            continue
        if known.account_id != record["account"]:
            raise LedgerCorrupt("ledger_corrupt", "a deletion ID appears for two accounts")
        entries[deletion_id] = Entry(
            deletion_id, known.account_id, state if STRENGTH[state] > STRENGTH[known.state] else known.state,
            known.status_hash or record.get("status"), min(known.first_at, first), max(known.last_at, last),
            known.completed_at or completed)
    return entries


# --- The file ------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Placement:
    """Where a ledger must be, as the database's binding (or `ledger init`) says."""
    require_mount: bool
    ledger_id: str | None = None


class Ledger:
    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        self.marker_path = self.path.with_name(MARKER)

    # --- Where it lives ----------------------------------------------------------------------------------

    def check_place(self, placement: Placement) -> None:
        """Read-only checks of the folder, the volume, the marker and the file. Raises LedgerCorrupt with a reason:
        a relative or symlinked path, a folder others can write, no mounted volume where one is required, a
        marker that is missing or names another ledger, a missing file, or a file others can read."""
        if not self.path.is_absolute():
            raise LedgerCorrupt("ledger_path_unsafe", "the path isn't absolute")
        folder = self.path.parent
        if os.path.realpath(folder) != os.path.abspath(folder):
            raise LedgerCorrupt("ledger_path_unsafe", "the folder is, or passes through, a symbolic link")
        try:
            info = os.lstat(folder)
        except FileNotFoundError:
            raise LedgerCorrupt("volume_not_mounted", "the folder doesn't exist") from None
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise LedgerCorrupt("ledger_permissions", "the folder isn't a private folder of this user")
        if placement.require_mount and not os.path.ismount(folder):
            raise LedgerCorrupt("volume_not_mounted", "the folder isn't a mounted volume")
        marker = self.read_marker()
        if marker is None:
            raise LedgerCorrupt("marker_mismatch", "the folder has no JoySide AI ledger marker")
        if placement.ledger_id is not None and marker.get("ledger") != placement.ledger_id:
            raise LedgerCorrupt("marker_mismatch", "the folder's marker names another ledger")
        try:
            info = os.lstat(self.path)
        except FileNotFoundError:
            raise LedgerCorrupt("ledger_missing", "the ledger file isn't there") from None
        self._private(info)

    @staticmethod
    def _private(info: os.stat_result) -> None:
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise LedgerCorrupt("ledger_permissions", "the ledger isn't a regular file private to this user")

    def read_marker(self) -> dict | None:
        try:
            info = os.lstat(self.marker_path)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                return None
            record = decode(self.marker_path.read_text())
        except (OSError, UnicodeDecodeError):
            return None
        return record if record and record.get("type") == "marker" else None

    def check(self) -> None:
        """Usable for writing: the place is private and the file is there. Never creates anything. Raises
        LedgerUnavailable (with the reason), for availability checks."""
        try:
            self.check_place(Placement(require_mount=False))
        except LedgerCorrupt as problem:
            raise LedgerUnavailable(problem.reason) from None

    # --- Reading -------------------------------------------------------------------------------------------

    @contextmanager
    def _locked(self, *, exclusive: bool):
        """The lock file holds nothing. It is made by the first writer; a reader before then has nothing to wait for."""
        flags = (os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW) if exclusive else (os.O_RDONLY | os.O_NOFOLLOW)
        try:
            fd = os.open(self.lock_path, flags, 0o600)
        except FileNotFoundError:
            yield
            return
        try:
            self._private(os.fstat(fd))
            fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            yield
        finally:
            os.close(fd)                # closing releases the lock

    def _read_fd(self, fd: int) -> bytes:
        self._private(os.fstat(fd))
        chunks, offset = [], 0
        while chunk := os.pread(fd, 1 << 20, offset):
            chunks.append(chunk)
            offset += len(chunk)
        return b"".join(chunks)

    def _read_path(self) -> bytes:
        fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            return self._read_fd(fd)
        finally:
            os.close(fd)

    def read_sync(self) -> tuple[bytes, os.stat_result]:
        """The whole file and its status, under a shared lock. Never creates the ledger."""
        try:
            with self._locked(exclusive=False):
                fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
                try:
                    return self._read_fd(fd), os.fstat(fd)
                finally:
                    os.close(fd)
        except FileNotFoundError:
            raise LedgerUnavailable("ledger_missing") from None
        except OSError:
            raise LedgerUnavailable("ledger_unreadable") from None

    def parsed_sync(self) -> Parsed:
        return parse(self.read_sync()[0])

    def records_sync(self) -> list[dict]:
        return self.parsed_sync().events()

    def entries_sync(self) -> dict[str, Entry]:
        return fold(self.records_sync())

    async def entries(self) -> dict[str, Entry]:
        return await asyncio.to_thread(self.entries_sync)

    # --- Making one ----------------------------------------------------------------------------------------

    def init_sync(self, deployment_id: str, *, require_mount: bool, ledger_id: str | None = None,
                  events: list[dict] | None = None) -> dict:
        """Write a new ledger: its marker, then its header (and, for `adopt`, the events, chained afresh). Refuses
        if either already exists. Returns the header."""
        if not deployment_id or len(deployment_id) > 64:
            raise ValueError("A deployment ID of 1 to 64 characters is required.")
        if self.path.exists() or self.path.is_symlink():
            raise FileExistsError("A ledger already exists here; it is never overwritten.")
        if self.marker_path.exists() or self.marker_path.is_symlink():
            raise FileExistsError("This folder already has a ledger marker; initialise a ledger only in an empty folder.")
        folder = self.path.parent
        if os.path.realpath(folder) != os.path.abspath(folder):
            raise LedgerCorrupt("ledger_path_unsafe", "the folder is, or passes through, a symbolic link")
        info = os.lstat(folder)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise LedgerCorrupt("ledger_permissions", "the folder isn't a private folder of this user")
        if require_mount and not os.path.ismount(folder):
            raise LedgerCorrupt("volume_not_mounted", "the folder isn't a mounted volume")
        ledger_id = ledger_id or str(uuid4())
        now = _stamp(datetime.now(timezone.utc))
        anchor = (0, genesis(ledger_id))
        header = {"v": VERSION, "type": "header", "ledger": ledger_id, "deployment": deployment_id,
                  "created": now, "base": {"seq": anchor[0], "hash": anchor[1]}}
        marker = {"type": "marker", "ledger": ledger_id, "deployment": deployment_id, "created": now}
        content = line_text(header) + "\n" + "".join(text + "\n" for text in chain(events or [], anchor))
        parse(content.encode())             # what is written must read back
        with self._locked(exclusive=True):
            self._create(self.marker_path, (line_text(marker) + "\n").encode(), replace_existing=False)
            self._create(self.path, content.encode(), replace_existing=False)
            self._sync_folder()
        return header

    def _create(self, path: Path, data: bytes, *, replace_existing: bool) -> None:
        flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | (os.O_TRUNC if replace_existing else os.O_EXCL)
        fd = os.open(path, flags, 0o600)
        try:
            _write_all(fd, data)
            os.fsync(fd)
            if os.fstat(fd).st_size != len(data):
                raise OSError("short write")
        finally:
            os.close(fd)

    def _sync_folder(self) -> None:
        fd = os.open(self.path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    # --- Writing -------------------------------------------------------------------------------------------

    def append_sync(self, event: str, deletion_id: str, account_id: str, at: datetime,
                    status_hash: str | None = None, *, committed_seq: int | None = None, **extra) -> tuple[int, str]:
        """Add one event, chained to the last whole line, and fsync it. Returns its (seq, hash). A torn tail left
        by a crash is cut off first, but only when it lies after `committed_seq` (the database's watermark): a
        history the database has recorded is never written over. Never creates the ledger."""
        record = event_record(event, deletion_id, account_id, at, status_hash, **extra)
        try:
            with self._locked(exclusive=True):
                try:
                    fd = os.open(self.path, os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW)
                except FileNotFoundError:
                    raise LedgerUnavailable("ledger_missing") from None
                try:
                    parsed = parse(self._read_fd(fd))
                    last_whole = parsed.lines[-1].seq if parsed.lines else parsed.base[0]
                    if parsed.torn:
                        if committed_seq is not None and committed_seq > last_whole:
                            raise LedgerCorrupt("ledger_truncated", "a recorded line was cut short")
                        os.ftruncate(fd, parsed.complete_end)
                        os.fsync(fd)
                    elif parsed.unterminated is not None:
                        _write_all(fd, b"\n")            # a whole line missing only its newline is kept
                    seq, previous = parsed.head
                    text = line_text({**record, "seq": seq + 1, "prev": previous})
                    _write_all(fd, (text + "\n").encode())
                    os.fsync(fd)
                    return seq + 1, line_hash(text)
                finally:
                    os.close(fd)
        except OSError:
            raise LedgerUnavailable("ledger_unwritable") from None

    async def append(self, event: str, deletion_id: str, account_id: str, at: datetime,
                     status_hash: str | None = None, *, committed_seq: int | None = None, **extra) -> tuple[int, str]:
        return await asyncio.to_thread(self.append_sync, event, deletion_id, account_id, at, status_hash,
                                       committed_seq=committed_seq, **extra)

    # --- Compaction ----------------------------------------------------------------------------------------

    def compact_sync(self, keep, *, watermark_seq: int, older_than: datetime, min_lines: int = 1) -> int:
        """Drop the oldest lines, never past `watermark_seq` (so the database can still verify its watermark),
        and only lines written before `older_than`. Deletions `keep(entry)` wants that have any of the dropped
        lines are first restated as `carry` events at the end. Lines that stay are copied byte for byte, so their
        sequence numbers and hashes don't change, and the new header's anchor is the last dropped line. Atomic:
        a verified copy replaces the ledger. Returns the number of lines dropped."""
        try:
            with self._locked(exclusive=True):
                parsed = parse(self._read_path())
                if parsed.torn or parsed.unterminated is not None:
                    return 0                       # the next append settles the tail first
                cut = parsed.base[0]
                for line in parsed.lines:
                    if line.seq > watermark_seq or datetime.fromisoformat(line.record["at"]) >= older_than:
                        break
                    cut = line.seq
                if cut - parsed.base[0] < min_lines:
                    return 0
                entries = fold(parsed.events())
                wanted = {deletion for deletion, entry in entries.items() if keep(entry)}
                dropped = [line for line in parsed.lines if line.seq <= cut]
                last_of = {line.record["deletion"]: line for line in dropped}
                carry = [entries[deletion] for deletion in sorted(last_of) if deletion in wanted]
                if carry:
                    self._append_carry(parsed, carry, last_of)
                    parsed = parse(self._read_path())
                anchor = (cut, parsed.hash_at(cut))
                header = {**parsed.header, "base": {"seq": anchor[0], "hash": anchor[1]},
                          "compacted": _stamp(datetime.now(timezone.utc))}
                data = self._read_path()
                start = next(line.end for line in parsed.lines if line.seq == cut)
                copy = (line_text(header) + "\n").encode() + data[start:]
                check = parse(copy)
                if check.head != parsed.head or check.base != anchor or not wanted <= set(fold(check.events())):
                    raise OSError("the compacted copy doesn't match")
                temporary = self.path.with_name(self.path.name + ".compact")
                self._create(temporary, copy, replace_existing=True)
                os.replace(temporary, self.path)
                self._sync_folder()
                return len(dropped)
        except OSError:
            raise LedgerUnavailable("ledger_unwritable") from None

    def _append_carry(self, parsed: Parsed, carry: list[Entry], last_of: dict[str, Line]) -> None:
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW)
        try:
            seq, previous = parsed.head
            now = datetime.now(timezone.utc)
            for entry in carry:
                of = last_of[entry.deletion_id]
                extra = {"state": entry.state, "first": _stamp(entry.first_at), "last": _stamp(entry.last_at),
                         "of": {"seq": of.seq, "hash": of.hash}}
                if entry.completed_at:
                    extra["completed"] = _stamp(entry.completed_at)
                record = event_record(CARRY, entry.deletion_id, entry.account_id, now, entry.status_hash, **extra)
                text = line_text({**record, "seq": seq + 1, "prev": previous})
                _write_all(fd, (text + "\n").encode())
                seq, previous = seq + 1, line_hash(text)
            os.fsync(fd)
        finally:
            os.close(fd)

    async def compact(self, keep, *, watermark_seq: int, older_than: datetime, min_lines: int = 1) -> int:
        return await asyncio.to_thread(self.compact_sync, keep, watermark_seq=watermark_seq, older_than=older_than,
                                       min_lines=min_lines)


def chain(records: list[dict], anchor: tuple[int, str]) -> list[str]:
    """Event records as v2 lines, chained from `anchor`."""
    seq, previous, lines = anchor[0], anchor[1], []
    for record in records:
        clean = {key: value for key, value in record.items() if key not in ("seq", "prev", "v", "type")}
        text = line_text({**clean, "v": VERSION, "type": "event", "seq": seq + 1, "prev": previous})
        lines.append(text)
        seq, previous = seq + 1, line_hash(text)
    return lines


def _write_all(fd: int, data: bytes) -> None:
    written = 0
    while written < len(data):
        count = os.write(fd, data[written:])
        if count <= 0:
            raise OSError("short write")
        written += count


# --- Format v1, for `ledger adopt` ---------------------------------------------------------------------------

def read_v1(data: bytes) -> list[dict]:
    """The events of a v1 ledger (no header, no chain). Every line but a torn, unterminated last one must be
    whole. Raises LedgerCorrupt otherwise."""
    try:
        lines = data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        raise LedgerCorrupt("ledger_corrupt", "not UTF-8") from None
    unterminated = lines.pop()
    records = []
    for index, line in enumerate(lines + ([unterminated] if unterminated else [])):
        record = decode(line)
        if record is not None and record.get("type") == "header":
            raise LedgerCorrupt("ledger_header", "this is already a v2 ledger")
        if record is None or record.get("event") not in EVENTS or not record.get("deletion") or not record.get("account"):
            if index == len(lines):
                continue                       # a torn final write, never acknowledged
            raise LedgerCorrupt("ledger_corrupt", f"v1 line {index + 1} can't be read")
        records.append({key: record[key] for key in ("event", "deletion", "account", "at", "status") if key in record})
    return records
