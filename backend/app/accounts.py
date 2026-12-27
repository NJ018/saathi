"""Operator commands for account deletion and its ledger. Run from backend/ with the backend's environment:

    python -m app.accounts status
    python -m app.accounts reconcile --backend-stopped [--ledger COPY ...] [--no-run]
    python -m app.accounts quarantined
    python -m app.accounts confirm DELETION_ID
    python -m app.accounts release DELETION_ID
    python -m app.accounts ledger-sync
    python -m app.accounts ledger init --deployment NAME [--path PATH] [--require-mount] --backend-stopped
    python -m app.accounts ledger bind [--path PATH] [--require-mount] --backend-stopped
    python -m app.accounts ledger check
    python -m app.accounts ledger adopt --deployment NAME [--path PATH] [--require-mount] --backend-stopped

`reconcile` is for a database restored from a backup (docs/SETTINGS_PRIVACY.md#restoring-a-backup). It exits 0
when every deletion is verified, 2 when some accounts are quarantined (fenced; review them before or after
reopening), 3 when a deletion is still incomplete (don't reopen), and 1 on an error. The `ledger` commands
provision and check the deletion ledger (docs/DEPLOYMENT.md#operator-commands); `ledger check` only reads.
Commands that change anything refuse to run unless the operator says the backend is stopped on every host.
Output holds counts, codes and deletion IDs only, never emails or content.
"""
import argparse
import asyncio
import sys

from app.config import settings
from app.db import fence, session as database
from app.graph.fenced_saver import open_saver
from app.services import account_deletion as deletion
from app.services import deletion_reconcile as reconcile
from app.services import ledger_admin
from app.services.deletion_ledger import Ledger, LedgerCorrupt, LedgerUnavailable
from app.services.ledger_guard import LedgerRefused, guard


def parser() -> argparse.ArgumentParser:
    commands = argparse.ArgumentParser(prog="python -m app.accounts")
    sub = commands.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="deletions by state, and whether this server can delete accounts")
    run = sub.add_parser("reconcile", help="after restoring a database backup, with the backend stopped")
    run.add_argument("--backend-stopped", action="store_true", help="confirm no backend process is running")
    run.add_argument("--ledger", action="append", default=[], help="another copy of the ledger to merge in")
    run.add_argument("--no-run", action="store_true", help="set the deletions up but don't run them here")
    sub.add_parser("quarantined", help="deletions the ledger couldn't settle, and intents left open")
    for name in ("confirm", "release"):
        settle = sub.add_parser(name, help=f"{name} a quarantined deletion" + (" or open intent" if name == "release" else ""))
        settle.add_argument("deletion_id")
    sub.add_parser("ledger-sync", help="record in the ledger what the database knows")
    ledger = sub.add_parser("ledger", help="provision and check the deletion ledger")
    actions = ledger.add_subparsers(dest="action", required=True)
    for name, text in (("init", "make a new ledger and bind this database to it"),
                       ("bind", "bind this database to an existing ledger, or move its ledger"),
                       ("adopt", "convert a format v1 ledger to v2 and bind this database to it")):
        action = actions.add_parser(name, help=text)
        if name != "bind":
            action.add_argument("--deployment", required=True, help="a name for this deployment (1-64 characters)")
        action.add_argument("--path", help="the ledger file (default: ACCOUNT_DELETION_LEDGER_PATH or the image's path)")
        action.add_argument("--require-mount", action="store_true", default=None,
                            help="development only: require a mounted volume (always required in staging and production)")
        action.add_argument("--backend-stopped", action="store_true", help="confirm no backend process is running")
    actions.add_parser("check", help="verify the ledger and the binding, read-only")
    return commands


async def main(argv: list[str]) -> int:
    options = parser().parse_args(argv)
    try:
        with fence.lifted():
            return await command(options)
    except (LedgerUnavailable, LedgerCorrupt, LedgerRefused) as error:
        reason = getattr(error, "reason", type(error).__name__)
        print(f"The ledger can't be used ({reason}). Run `python -m app.accounts ledger check`.", file=sys.stderr)
        return 1
    except ledger_admin.AdminRefused as refused:
        print(f"Refused ({refused.reason}): {refused}", file=sys.stderr)
        return 1
    finally:
        guard.reset()
        await database.engine.dispose()


def stopped(options) -> bool:
    if getattr(options, "backend_stopped", False):
        return True
    print("Stop the backend on every host, then run again with --backend-stopped.", file=sys.stderr)
    return False


async def attached() -> Ledger:
    """The ledger, verified as startup would (without the restored-database check reconcile exists for)."""
    await guard.operator_attach()
    return guard.ledger


async def ledger_command(options) -> int:
    if options.action == "check":
        report = await ledger_admin.check()
        for name, result in report.checks:
            print(f"{name}: {result}")
        if report.head is not None:
            print(f"ledger head: {report.head}" + (f", database watermark: {report.watermark}"
                                                  if report.watermark is not None else ""))
        print("ok" if report.ok else "problems found")
        return 0 if report.ok else 1
    if not stopped(options):
        return 1
    if options.action == "init":
        binding = await ledger_admin.initialise(options.deployment, options.path, require_mount=options.require_mount)
        print(f"Ledger {binding.ledger_id} initialised for {binding.deployment_id}; this database is bound to it.")
        return 0
    if options.action == "bind":
        binding = await ledger_admin.bind(options.path, require_mount=options.require_mount)
        print(f"Bound to ledger {binding.ledger_id} at sequence {binding.head_seq}.")
        return 0
    binding, backup = await ledger_admin.adopt(options.deployment, options.path, require_mount=options.require_mount)
    print(f"Adopted into ledger {binding.ledger_id} (sequence {binding.head_seq}); the v1 original is at {backup.name}.")
    return 0


async def command(options) -> int:
    if options.command == "ledger":
        return await ledger_command(options)
    if options.command == "status":
        try:
            book = await attached()
        except LedgerRefused as refused:
            book = None
            print(f"ledger: {refused.reason}")
        ready = deletion.availability()
        print("available" if ready.available else f"unavailable: {', '.join(ready.reasons)}")
        counts: dict[str, int] = {}
        for row in await reconcile.repository_markers():
            key = f"{row.status}/{row.stage}"
            counts[key] = counts.get(key, 0) + 1
        for key, count in sorted(counts.items()):
            print(f"{key}: {count}")
        if book is not None:
            print(f"open intents: {len(await reconcile.open_intents(book))}")
            behind = await deletion.database_behind()
            print(f"missing from the database: {behind}" + (" (restored? run reconcile)" if behind else ""))
        return 0
    if options.command == "quarantined":
        book = await attached()
        for row in await reconcile.quarantined():
            print(row.deletion_id, row.requested_at.isoformat())
        for entry in await reconcile.open_intents(book):
            print(entry.deletion_id, entry.first_at.isoformat(), "open intent, no marker")
        return 0
    if options.command in ("confirm", "release"):
        book = await attached()
        if not await reconcile.settle(book, options.deletion_id, options.command):
            print("No quarantined deletion or open intent has that ID.", file=sys.stderr)
            return 1
        print(f"{options.command}ed {options.deletion_id}")
        return 0
    if options.command == "ledger-sync":
        await attached()
        await deletion.sync_ledger()
        await guard.advance_to_head()
        return 0
    if not stopped(options):
        return 1
    book = await attached()
    copies = [Ledger(path) for path in options.ledger]
    async with open_saver(settings.database_url, settings.checkpoint_path) as saver:
        report = await reconcile.reconcile(saver, book, copies, run=not options.no_run)
    await guard.advance_to_head()
    print(f"sessions revoked: {report.sessions_revoked}")
    print(f"deletions run again: {len(report.rerun)}, verified: {len(report.verified)}, "
          f"incomplete: {len(report.incomplete)}")
    for deletion_id in report.incomplete:
        print(f"incomplete: {deletion_id}")
    for deletion_id in report.quarantined:
        print(f"quarantined: {deletion_id}")
    if guard.state == "operator":
        print("This database isn't bound to the ledger yet: after this, run "
              "`python -m app.accounts ledger bind --backend-stopped`.")
    if report.exit_code == 0:
        print("Every deletion is verified. The backend can be started.")
    elif report.exit_code == 2:
        print("Quarantined accounts are fenced. Review each with `confirm` or `release`.")
    else:
        print("Some deletions aren't finished. Don't start the backend; run reconcile again.")
    return report.exit_code


if __name__ == "__main__":
    from app.core.logging import configure_logging

    configure_logging(log_format="text")
    sys.exit(asyncio.run(main(sys.argv[1:])))
