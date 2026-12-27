"""Account write fencing (docs/SETTINGS_PRIVACY.md#account-fence).

Every database transaction made while serving a signed-in account carries that account's fence, so nothing
can be written for an account once its deletion has started:

* PostgreSQL: the transaction's first statements take `pg_advisory_xact_lock_shared` on the account's key
  (waiting at most `LOCK_TIMEOUT_MS`) and then look for an `account_deletions` row. Starting a deletion takes
  the same key exclusively, so it waits for every transaction already running for the account, and every
  transaction that starts later sees the row and rolls back. Advisory locks live in the database server, so
  this holds across processes and machines.
* SQLite (development): just before commit, after flushing, the transaction looks for the row. A transaction
  that wrote holds SQLite's only write lock by then, so a deletion committed either before it (seen, and the
  transaction rolls back) or after it (and the deletion's erase pass removes what it wrote).

States, carried in a context variable that asyncio tasks inherit:

* `Scope(account_id)`: serving that account. Set by `current_account`, and around sign-in.
* `LIFTED`: operator work that may write for any account: startup routines, migrations, the deletion worker
  and the `python -m app.accounts` commands. Deleting rows is always safe; these paths decide for themselves.
* `STRICT`: everything else, and the state every HTTP request starts in.

Whatever issued it (ORM, Core, raw SQL, bulk statements, a direct connection), a write to an application
table in the `STRICT` state, or under a `Scope` whose transaction wasn't fenced for that account, fails with
`UnfencedWrite` before it reaches the database. LangGraph's checkpoint savers don't use SQLAlchemy and are
fenced separately (app.graph.fenced_saver).

The module also watches, per HTTP request, for two patterns that could stall a deletion: a transaction left
open while a companion's provider call runs, and a second fenced transaction opened by the same task while
its first is still open (a shared lock queued behind a waiting deletion would then wait on itself). Both are
logged; the tests raise instead (`POLICY`).
"""
from __future__ import annotations

import asyncio
import logging
import re
import weakref
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.logging import log_event

logger = logging.getLogger(__name__)

LOCK_TIMEOUT_MS = 5_000
POLICY = "log"          # "raise" in the tests
FENCE_INFO = "saathi_fence"


@dataclass(frozen=True)
class Scope:
    account_id: str


class _State:
    def __init__(self, name: str):
        self.name = name

    def __repr__(self) -> str:
        return self.name


LIFTED = _State("LIFTED")
STRICT = _State("STRICT")
# What code outside any request and outside `lifted()` gets. The tests make their own setup code an operator.
DEFAULT = STRICT

_state: ContextVar[object | None] = ContextVar("saathi_fence", default=None)
_request: ContextVar["RequestTrack | None"] = ContextVar("saathi_fence_request", default=None)


class AccountDeleting(AppError):
    status_code = 410
    code = "account_deleted"
    detail = "This account is being deleted."


class FenceBusy(AppError):
    status_code = 503
    code = "account_busy"
    detail = "JoySide AI is busy with this account. Try again in a moment."


class UnfencedWrite(RuntimeError):
    """A write that no account fence or operator lift covers. A programming error: it never reaches the database."""


class FenceViolation(RuntimeError):
    """Raised instead of logged when POLICY is "raise"."""


class RequestTrack:
    """The sessions opened while serving one HTTP request, with the task that opened each, and the task that
    serves the request itself (the one `current_account` ran in)."""

    def __init__(self):
        self.sessions: weakref.WeakKeyDictionary[Session, object] = weakref.WeakKeyDictionary()
        self.main = None


def current() -> object:
    state = _state.get()
    return DEFAULT if state is None else state


def enter_request():
    """Called by the request middleware: every request starts STRICT, whatever the process default is."""
    return _state.set(STRICT), _request.set(RequestTrack())


def leave_request(tokens) -> None:
    state, track = tokens
    _request.reset(track)
    _state.reset(state)


def bind_account(account_id: str) -> None:
    """Fence the rest of this request (and the tasks it starts) to `account_id`."""
    _state.set(Scope(account_id))
    track = _request.get()
    if track is not None and _running_loop():
        track.main = asyncio.current_task()


@contextmanager
def account(account_id: str):
    token = _state.set(Scope(account_id))
    try:
        yield
    finally:
        _state.reset(token)


@contextmanager
def lifted():
    token = _state.set(LIFTED)
    try:
        yield
    finally:
        _state.reset(token)


def account_key(account_id: str) -> str:
    return f"saathi-account:{account_id}"


@lru_cache(maxsize=1)
def guarded_tables() -> frozenset[str]:
    from app.db.models import Base
    return frozenset(Base.metadata.tables)


WRITE = re.compile(r'\b(?:INSERT\s+(?:OR\s+\w+\s+)?INTO|REPLACE\s+INTO|UPDATE|DELETE\s+FROM)\s+(?:ONLY\s+)?"?([A-Za-z_]\w*)"?',
                   re.IGNORECASE)


@lru_cache(maxsize=4096)
def written_tables(statement: str) -> frozenset[str]:
    """Application tables a statement writes. `FOR UPDATE` and `DO UPDATE SET` name no table, so they don't count."""
    return frozenset(name.lower() for name in WRITE.findall(statement)) & guarded_tables()


def _report(kind: str, where: str) -> None:
    if POLICY == "raise":
        raise FenceViolation(f"{kind}: {where}")
    log_event(logger, f"fence_{kind}", level=logging.WARNING, where=where)


def check_marker(connection, account_id: str) -> None:
    status = connection.execute(text("SELECT status FROM account_deletions WHERE user_id = :user"),
                                {"user": account_id}).scalar()
    if status is not None:
        raise AccountDeleting()


def _take_shared_lock(connection, account_id: str) -> None:
    prior = connection.execute(text("SELECT current_setting('lock_timeout')")).scalar()
    connection.execute(text(f"SET LOCAL lock_timeout = '{int(LOCK_TIMEOUT_MS)}ms'"))
    try:
        connection.execute(text("SELECT pg_advisory_xact_lock_shared(hashtextextended(:key, 0))"),
                           {"key": account_key(account_id)})
    except DBAPIError as error:
        if getattr(error.orig, "sqlstate", None) == "55P03":        # lock_not_available
            raise FenceBusy() from None
        raise
    connection.execute(text("SELECT set_config('lock_timeout', :prior, true)"), {"prior": prior})


def take_exclusive_lock(connection, account_id: str, timeout_ms: int = 15_000) -> None:
    """For starting a deletion (PostgreSQL only): wait for the account's running transactions, block new ones."""
    connection.execute(text(f"SET LOCAL lock_timeout = '{int(timeout_ms)}ms'"))
    try:
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                           {"key": account_key(account_id)})
    except DBAPIError as error:
        if getattr(error.orig, "sqlstate", None) == "55P03":
            raise FenceBusy() from None
        raise


@event.listens_for(Session, "after_begin")
def _after_begin(session, transaction, connection) -> None:
    state = current()
    track = _request.get()
    if isinstance(state, Scope):
        if track is not None:
            task = asyncio.current_task() if _running_loop() else None
            if any(other is not session and owner is task and other.in_transaction()
                   for other, owner in list(track.sessions.items())):
                _report("nested_transaction", "a second fenced transaction in one task")
        if connection.dialect.name == "postgresql":
            _take_shared_lock(connection, state.account_id)
            check_marker(connection, state.account_id)
        connection.info[FENCE_INFO] = (state.account_id, connection.get_transaction())
    if track is not None:
        track.sessions[session] = asyncio.current_task() if _running_loop() else None


@event.listens_for(Session, "before_commit")
def _before_commit(session) -> None:
    state = current()
    if not isinstance(state, Scope):
        return
    session.flush()             # pending changes take SQLite's write lock before the check
    connection = session.connection()
    if connection.dialect.name == "sqlite":
        check_marker(connection, state.account_id)


@event.listens_for(Engine, "before_cursor_execute")
def _guard(connection, cursor, statement, parameters, context, executemany) -> None:
    tables = written_tables(statement)
    if not tables:
        return
    state = current()
    if state is LIFTED:
        return
    if isinstance(state, Scope):
        fenced = connection.info.get(FENCE_INFO)
        transaction = connection.get_transaction()
        if fenced and transaction is not None and fenced[0] == state.account_id and fenced[1] is transaction:
            return
    raise UnfencedWrite(f"write to {sorted(tables)[0]} outside an account fence ({state!r})")


def assert_no_open_transaction(where: str) -> None:
    """Call before a provider call. Neither the calling task nor the task serving the request (which may be
    waiting for it) may have a database transaction open across the call. Other tasks the request started
    run on their own, so their short transactions don't count."""
    track = _request.get()
    if track is None or not _running_loop():
        return
    owners = {asyncio.current_task(), track.main} - {None}
    if any(owner in owners and session.in_transaction() for session, owner in list(track.sessions.items())):
        _report("transaction_during_provider_call", where)


def _running_loop() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False
