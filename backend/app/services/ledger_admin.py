"""Operator workflows for the deletion ledger: `ledger init`, `bind`, `check` and `adopt`
(docs/DEPLOYMENT.md#operator-commands). Run with the backend stopped, through `python -m app.accounts`.

* `init` makes a new ledger and binds this database to it. It never overwrites a ledger or a marker, and
  refuses a database that is already bound or holds unresolved deletions (pending or quarantined).
* `bind` binds a database that has no binding to an existing ledger (one restored from before `init`, after
  `reconcile`), or moves a bound database's ledger to a new path. It never changes the ledger's identity or
  moves the watermark back, and never lowers the mount requirement.
* `check` reports, read-only, everything startup would check.
* `adopt` turns a format v1 ledger into v2: the original is copied aside first, every whole v1 event (open
  intents included) is kept, and a verified copy replaces it in one rename; then the database is bound.
"""
from __future__ import annotations

import asyncio
import os
import stat
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select, update

from app.config import settings
from app.db import fence, session as database
from app.db.models import AccountDeletion, DeploymentLedger, utcnow
from app.services.deletion_ledger import (Ledger, LedgerCorrupt, LedgerUnavailable, Placement, chain, fold, line_text,
                                          parse, read_v1, verify)
from app.services.ledger_guard import (DEFAULT_LEDGER_PATH, PROTECTED_ENVIRONMENTS, Binding, load_binding,
                                       protection)


class AdminRefused(RuntimeError):
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


def _mount_required(explicit: bool | None = None) -> bool:
    """Staging and production always need a mounted volume. Development can ask for one."""
    if settings.saathi_environment in PROTECTED_ENVIRONMENTS:
        return True
    return settings.account_deletion_ledger_require_mount if explicit is None else explicit


def _path(path: str | None) -> str:
    return os.path.abspath(path or settings.account_deletion_ledger_path or DEFAULT_LEDGER_PATH)


async def _no_binding_and_nothing_unresolved(*, allow_unresolved: bool = False) -> None:
    with fence.lifted():
        async with database.SessionLocal() as db:
            if await db.get(DeploymentLedger, 1) is not None:
                raise AdminRefused("already_bound", "This database is already bound to a deletion ledger.")
            unresolved = await db.scalar(select(func.count()).select_from(AccountDeletion)
                                         .where(AccountDeletion.status.in_(("pending", "quarantined"))))
            await db.commit()
    if unresolved and not allow_unresolved:
        raise AdminRefused("unresolved_deletions", f"{unresolved} deletion(s) are pending or quarantined. They need "
                           "the ledger that accepted them: restore it and use `ledger bind`, not a new ledger.")


async def _insert_binding(header: dict, path: str, requires_mount: bool, head: tuple[int, str]) -> Binding:
    now = utcnow()
    with fence.lifted():
        async with database.SessionLocal() as db:
            db.add(DeploymentLedger(id=1, deployment_id=header["deployment"], ledger_id=header["ledger"], ledger_path=path,
                                    requires_mount=requires_mount, head_seq=head[0], head_hash=head[1],
                                    bound_at=now, updated_at=now))
            await db.commit()
    return Binding(header["deployment"], header["ledger"], path, requires_mount, head[0], head[1])


async def initialise(deployment_id: str, path: str | None = None, *, require_mount: bool | None = None) -> Binding:
    """`ledger init`."""
    await _no_binding_and_nothing_unresolved()
    path, mount = _path(path), _mount_required(require_mount)
    try:
        header = await asyncio.to_thread(Ledger(path).init_sync, deployment_id, require_mount=mount)
    except FileExistsError as exists:
        raise AdminRefused("ledger_exists", str(exists)) from None
    except LedgerCorrupt as problem:
        raise AdminRefused(problem.reason, str(problem)) from None
    base = header["base"]
    return await _insert_binding(header, path, mount, (base["seq"], base["hash"]))


async def bind(path: str | None = None, *, require_mount: bool | None = None) -> Binding:
    """`ledger bind`."""
    from app.services.account_deletion import markers_by_deletion, missing_from_database
    binding = await load_binding()
    if binding is None:
        path, mount = _path(path), _mount_required(require_mount)
        ledger = Ledger(path)
        try:
            await asyncio.to_thread(ledger.check_place, Placement(require_mount=mount))
            parsed = parse((await asyncio.to_thread(ledger.read_sync))[0])
        except (LedgerCorrupt, LedgerUnavailable) as problem:
            raise AdminRefused(problem.reason, str(problem)) from None
        marker = await asyncio.to_thread(ledger.read_marker)
        if marker is None or marker.get("ledger") != parsed.header["ledger"]:
            raise AdminRefused("marker_mismatch", "The folder's marker doesn't name this ledger.")
        if missing_from_database(fold(parsed.events()), await markers_by_deletion()):
            raise AdminRefused("database_behind_ledger", "The ledger has deletions this database doesn't: run "
                               "`python -m app.accounts reconcile --backend-stopped` first.")
        head = (parsed.lines[-1].seq, parsed.lines[-1].hash) if parsed.lines else parsed.base
        return await _insert_binding(parsed.header, path, mount, head)
    if path is None:
        raise AdminRefused("already_bound", "This database is already bound. To move its ledger, pass --path NEW.")
    new = Ledger(_path(path))
    try:
        await asyncio.to_thread(new.check_place, Placement(require_mount=binding.requires_mount, ledger_id=binding.ledger_id))
        parsed = parse((await asyncio.to_thread(new.read_sync))[0])
        verify(parsed, ledger_id=binding.ledger_id, deployment_id=binding.deployment_id,
               watermark=(binding.head_seq, binding.head_hash))
    except (LedgerCorrupt, LedgerUnavailable) as problem:
        raise AdminRefused(problem.reason, str(problem)) from None
    with fence.lifted():
        async with database.SessionLocal() as db:
            result = await db.execute(update(DeploymentLedger).where(
                DeploymentLedger.id == 1, DeploymentLedger.ledger_id == binding.ledger_id,
                DeploymentLedger.head_seq == binding.head_seq, DeploymentLedger.head_hash == binding.head_hash,
            ).values(ledger_path=str(new.path), updated_at=utcnow()).execution_options(synchronize_session=False))
            await db.commit()
    if result.rowcount != 1:
        raise AdminRefused("binding_changed", "The binding changed while moving; check again.")
    return Binding(binding.deployment_id, binding.ledger_id, str(new.path), binding.requires_mount,
                   binding.head_seq, binding.head_hash)


@dataclass
class Report:
    ok: bool
    checks: list[tuple[str, str]] = field(default_factory=list)     # (check, "ok" or a reason code)
    head: int | None = None
    watermark: int | None = None


async def check() -> Report:
    """`ledger check`: read-only. Never creates, appends, truncates or binds."""
    from app.services.account_deletion import markers_by_deletion, missing_from_database
    report = Report(ok=True)

    def note(name: str, result: str) -> None:
        report.checks.append((name, result))
        report.ok = report.ok and result in ("ok", "not_required")

    binding = await load_binding()
    reasons = await protection(binding)
    report.checks.append(("protected_by", ",".join(reasons) if reasons else "nothing"))      # informational
    note("binding", "ok" if binding else ("missing" if reasons else "not_required"))
    path = binding.ledger_path if binding else (os.path.abspath(settings.account_deletion_ledger_path)
                                                if settings.account_deletion_ledger_path else
                                                DEFAULT_LEDGER_PATH if reasons else None)
    if binding and settings.account_deletion_ledger_path and \
            os.path.abspath(settings.account_deletion_ledger_path) != binding.ledger_path:
        note("configured_path", "ledger_path_changed")
    if path is None:
        return report
    ledger = Ledger(path)
    placement = Placement(require_mount=binding.requires_mount if binding else _mount_required(),
                          ledger_id=binding.ledger_id if binding else None)
    try:
        await asyncio.to_thread(ledger.check_place, placement)
        note("place", "ok")
    except LedgerCorrupt as problem:
        note("place", problem.reason)
        return report
    try:
        parsed = parse((await asyncio.to_thread(ledger.read_sync))[0])
        note("chain", "ok" if not parsed.torn else "ok_with_uncommitted_tail")
        report.head = parsed.head[0]
    except (LedgerCorrupt, LedgerUnavailable) as problem:
        note("chain", problem.reason)
        return report
    if binding:
        report.watermark = binding.head_seq
        try:
            verify(parsed, ledger_id=binding.ledger_id, deployment_id=binding.deployment_id,
                   watermark=(binding.head_seq, binding.head_hash))
            note("watermark", "ok")
        except LedgerCorrupt as problem:
            note("watermark", problem.reason)
    behind = missing_from_database(fold(parsed.events()), await markers_by_deletion())
    note("database", "ok" if not behind else "database_behind_ledger")
    return report


async def adopt(deployment_id: str, path: str | None = None, *, require_mount: bool | None = None) -> tuple[Binding, Path]:
    """`ledger adopt`: v1 → v2. Returns the binding and where the original was copied."""
    await _no_binding_and_nothing_unresolved(allow_unresolved=True)
    path, mount = _path(path), _mount_required(require_mount)
    try:
        header, backup = await asyncio.to_thread(_adopt_file, Ledger(path), deployment_id, mount)
    except (LedgerCorrupt, LedgerUnavailable) as problem:
        raise AdminRefused(problem.reason, str(problem)) from None
    except FileExistsError as exists:
        raise AdminRefused("ledger_exists", str(exists)) from None
    parsed = parse((await asyncio.to_thread(Ledger(path).read_sync))[0])
    head = (parsed.lines[-1].seq, parsed.lines[-1].hash) if parsed.lines else parsed.base
    return await _insert_binding(header, path, mount, head), backup


def _adopt_file(ledger: Ledger, deployment_id: str, require_mount: bool) -> tuple[dict, Path]:
    if ledger.marker_path.exists() or ledger.marker_path.is_symlink():
        raise FileExistsError("This folder already has a v2 ledger marker.")
    folder = ledger.path.parent
    if os.path.realpath(folder) != os.path.abspath(folder):
        raise LedgerCorrupt("ledger_path_unsafe", "the folder is, or passes through, a symbolic link")
    info = os.lstat(folder)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise LedgerCorrupt("ledger_permissions", "the folder isn't a private folder of this user")
    if require_mount and not os.path.ismount(folder):
        raise LedgerCorrupt("volume_not_mounted", "the folder isn't a mounted volume")
    try:
        fd = os.open(ledger.path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        raise LedgerCorrupt("ledger_missing", "there is no v1 ledger to adopt") from None
    try:
        original = ledger._read_fd(fd)
    finally:
        os.close(fd)
    records = read_v1(original)
    from secrets import token_hex
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = ledger.path.with_name(f"{ledger.path.name}.v1-backup-{stamp}-{token_hex(3)}")
    ledger._create(backup, original, replace_existing=False)
    if backup.read_bytes() != original:
        raise OSError("the backup doesn't match the original")
    # A fresh header and chain, the same events.
    from uuid import uuid4
    from app.services.deletion_ledger import VERSION, genesis, _stamp
    ledger_id = str(uuid4())
    created = _stamp(datetime.now(timezone.utc))
    anchor = (0, genesis(ledger_id))
    header = {"v": VERSION, "type": "header", "ledger": ledger_id, "deployment": deployment_id, "created": created,
              "base": {"seq": anchor[0], "hash": anchor[1]}, "adopted_from_v1": backup.name}
    events = [{**record, "v": VERSION, "type": "event"} for record in records]
    content = (line_text(header) + "\n" + "".join(text + "\n" for text in chain(events, anchor))).encode()
    converted = parse(content)
    before, after = fold(records), fold(converted.events())
    if set(before) != set(after) or any(before[key] != after[key] for key in before):
        raise OSError("the converted ledger doesn't hold the same deletions")
    temporary = ledger.path.with_name(ledger.path.name + ".adopt")
    marker = {"type": "marker", "ledger": ledger_id, "deployment": deployment_id, "created": created}
    with ledger._locked(exclusive=True):
        ledger._create(temporary, content, replace_existing=True)
        ledger._create(ledger.marker_path, (line_text(marker) + "\n").encode(), replace_existing=False)
        try:
            os.replace(temporary, ledger.path)
        except OSError:
            # The original is untouched (and backed up): undo what this attempt added, so it can be tried again.
            for leftover in (ledger.marker_path, temporary):
                try:
                    os.unlink(leftover)
                except FileNotFoundError:
                    pass
            raise
        ledger._sync_folder()
    return header, backup

