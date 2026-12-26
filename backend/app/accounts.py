"""Operator commands for account deletion. Run from backend/ with the backend's environment:

    python -m app.accounts status
    python -m app.accounts reconcile --backend-stopped [--ledger COPY ...] [--no-run]
    python -m app.accounts quarantined
    python -m app.accounts confirm DELETION_ID
    python -m app.accounts release DELETION_ID
    python -m app.accounts ledger-sync

`reconcile` is for a database restored from a backup (docs/SETTINGS_PRIVACY.md#restoring-a-backup). It
refuses to run unless the operator says the backend is stopped on every host, and exits 0 when every
deletion is verified, 2 when some accounts are quarantined (fenced; review them before or after reopening),
3 when a deletion is still incomplete (don't reopen), and 1 on an error. Output holds counts and deletion
IDs only, never emails or content.
"""
import argparse
import asyncio
import sys

from app.config import settings
from app.db import fence, session as database
from app.graph.fenced_saver import open_saver
from app.services import account_deletion as deletion
from app.services import deletion_reconcile as reconcile
from app.services.deletion_ledger import Ledger, LedgerCorrupt, LedgerUnavailable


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
    return commands


def primary() -> Ledger:
    if not settings.account_deletion_ledger_path:
        raise SystemExit("ACCOUNT_DELETION_LEDGER_PATH isn't set.")
    return Ledger(settings.account_deletion_ledger_path)


async def main(argv: list[str]) -> int:
    options = parser().parse_args(argv)
    try:
        with fence.lifted():
            return await command(options)
    except (LedgerUnavailable, LedgerCorrupt) as error:
        print(f"The ledger can't be used: {type(error).__name__}.", file=sys.stderr)
        return 1
    finally:
        await database.engine.dispose()


async def command(options) -> int:
    if options.command == "status":
        ready = deletion.availability()
        print("available" if ready.available else f"unavailable: {', '.join(ready.reasons)}")
        counts: dict[str, int] = {}
        for row in await reconcile.repository_markers():
            key = f"{row.status}/{row.stage}"
            counts[key] = counts.get(key, 0) + 1
        for key, count in sorted(counts.items()):
            print(f"{key}: {count}")
        if settings.account_deletion_ledger_path:
            print(f"open intents: {len(await reconcile.open_intents(primary()))}")
            behind = await deletion.database_behind()
            print(f"missing from the database: {behind}" + (" (restored? run reconcile)" if behind else ""))
        return 0
    if options.command == "quarantined":
        for row in await reconcile.quarantined():
            print(row.deletion_id, row.requested_at.isoformat())
        if settings.account_deletion_ledger_path:
            for entry in await reconcile.open_intents(primary()):
                print(entry.deletion_id, entry.first_at.isoformat(), "open intent, no marker")
        return 0
    if options.command in ("confirm", "release"):
        if not await reconcile.settle(primary(), options.deletion_id, options.command):
            print("No quarantined deletion or open intent has that ID.", file=sys.stderr)
            return 1
        print(f"{options.command}ed {options.deletion_id}")
        return 0
    if options.command == "ledger-sync":
        primary().check()
        await deletion.sync_ledger()
        return 0
    if not options.backend_stopped:
        print("Stop the backend on every host, then run again with --backend-stopped.", file=sys.stderr)
        return 1
    book = primary()
    book.check()
    copies = [Ledger(path) for path in options.ledger]
    async with open_saver(settings.database_url, settings.checkpoint_path) as saver:
        report = await reconcile.reconcile(saver, book, copies, run=not options.no_run)
    print(f"sessions revoked: {report.sessions_revoked}")
    print(f"deletions run again: {len(report.rerun)}, verified: {len(report.verified)}, "
          f"incomplete: {len(report.incomplete)}")
    for deletion_id in report.incomplete:
        print(f"incomplete: {deletion_id}")
    for deletion_id in report.quarantined:
        print(f"quarantined: {deletion_id}")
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
