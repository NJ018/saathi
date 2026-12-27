"""Shared pieces for the account deletion tests: synthetic rows in every application table, a stand-in for
Supabase's admin API, and the ledger and settings deletion needs. Every account and value is synthetic."""
import base64
import os
from datetime import date, timedelta
from hashlib import sha256
from secrets import token_bytes
from uuid import uuid4

from sqlalchemy import func, insert, select

from app.config import settings
from app.db import fence
from app.db.models import (AuthSession, Base, ChatGroup, ChatGroupImage, ChatGroupMember, ChatGroupMemory,
                           ChatGroupMessage, ConversationThread, DiaryEntry, DiarySetting, GameMatch, GameMove,
                           GameParticipant, MemorySetting, MoodCheckin, MoodSetting, ProviderUsage, RelaxSession,
                           RelaxStory, UsageEvent, User, utcnow)
from app.repositories import account_deletion as repository
from app.services import account_deletion as deletion
from app.services import ledger_admin
from app.services.ledger_guard import LedgerGuard, load_binding
from app.services.supabase_admin import ProviderUncertain


def supabase_account() -> str:
    return f"supabase:{uuid4()}"


def status_token() -> str:
    return base64.urlsafe_b64encode(token_bytes(32)).rstrip(b"=").decode()


async def seed(db, user_id: str, *, tag: str = "") -> None:
    """One row (or a few) for the account in every table that can hold its data. Operator setup: lifted."""
    now, soon = utcnow(), utcnow() + timedelta(days=30)
    match, group = str(uuid4()), str(uuid4())
    key = f"{user_id}:friend:seeded-{tag or 'c1'}"
    with fence.lifted():
        rows = [
            (User, dict(id=user_id, name="Asha", age=30, preferred_language="english")),
            (AuthSession, dict(token_hash=sha256(os.urandom(16)).hexdigest(), user_id=user_id,
                               email="synthetic@example.test", expires_at=soon)),
            (UsageEvent, dict(user_id=user_id, persona="friend", message_chars=12)),
            (ProviderUsage, dict(user_id=user_id, usage_date=date.today(), provider="groq",
                                 metric=f"synthetic_{tag or 'seed'}_{uuid4().hex[:6]}", quantity=3)),
            (MemorySetting, dict(user_id=user_id)),
            (GameMatch, dict(id=match, user_id=user_id, game="ludo", difficulty="easy", status="active", state={},
                             commentary={}, version=1)),
            (GameParticipant, dict(match_id=match, seat=0, kind="user", marker="red")),
            (GameMove, dict(match_id=match, seq=1, seat=0, action={"roll": 3})),
            (ChatGroup, dict(id=group, user_id=user_id, status="active", name="Home", icon="home", tone="warm",
                             settings={})),
            (ChatGroupMember, dict(group_id=group, companion="friend", position=0)),
            (ChatGroupMessage, dict(id=str(uuid4()), group_id=group, epoch=1, seq=1, sender="user",
                                    text="synthetic group message")),
            (ChatGroupMemory, dict(id=str(uuid4()), group_id=group, kind="fact", content="synthetic", source_seq=1,
                                   expires_at=soon)),
            (ChatGroupImage, dict(group_id=group, media_type="image/png", width=1, height=1, size=4,
                                  digest="0" * 64, data=b"\x89PNG")),
            (RelaxSession, dict(id=str(uuid4()), user_id=user_id, activity="breathing", environment="garden",
                                language="english", status="finished", config={}, state={}, version=1)),
            (RelaxStory, dict(id=str(uuid4()), user_id=user_id, status="ready", language="english", theme="stars",
                              ages="adult", request_id=str(uuid4()), expires_at=soon)),
            (DiaryEntry, dict(id=str(uuid4()), user_id=user_id, client_id=str(uuid4()), version=1)),
            (DiarySetting, dict(user_id=user_id)),
            (MoodCheckin, dict(id=str(uuid4()), user_id=user_id, client_id=str(uuid4()), version=1)),
            (MoodSetting, dict(user_id=user_id)),
            (ConversationThread, dict(thread_key=key, user_id=user_id, history_key="friend", created_at=now,
                                      updated_at=now)),
        ]
        for model, values in rows:
            await db.execute(insert(model).values(**values))
        # Saved details, named only by the Memory Lane modules in app/.
        saved = Base.metadata.tables["saved_memories"]
        await db.execute(insert(saved).values(id=str(uuid4()), user_id=user_id, persona="friend", kind="fact",
                                              content="synthetic detail", expires_at=soon))
        await db.commit()


async def remaining(db, user_id: str) -> dict[str, int]:
    return await repository.remaining(db, user_id)


async def table_counts(db) -> dict[str, int]:
    counts = {}
    for name, table in Base.metadata.tables.items():
        counts[name] = await db.scalar(select(func.count()).select_from(table))
    return counts


async def totals(db) -> list[tuple]:
    """The all-accounts usage rows, which no deletion may change."""
    rows = await db.execute(select(ProviderUsage.usage_date, ProviderUsage.provider, ProviderUsage.metric,
                                   ProviderUsage.quantity).where(ProviderUsage.user_id == "*")
                            .order_by(ProviderUsage.provider, ProviderUsage.metric))
    return [tuple(row) for row in rows]


async def grant(db, token_hash: str, user_id: str, purpose: str = "delete_account") -> None:
    from app.repositories import sessions
    with fence.lifted():
        assert await sessions.grant(db, token_hash, user_id, purpose, utcnow())
        await db.commit()


class FakeProvider:
    """Supabase's admin API as the deletion stages see it. `identities` are the users it has."""

    def __init__(self, identities=(), *, configured=True):
        self.identities = set(identities)
        self.calls: list[tuple[str, str]] = []
        self.failures: list[str] = []        # reasons to raise, in order, before answering normally
        self.ready = configured
        self.keep_after_delete = 0            # deletes that report success but leave the user (ambiguous)

    def configured(self) -> bool:
        return self.ready

    def _maybe_fail(self):
        if self.failures:
            raise ProviderUncertain(self.failures.pop(0))

    async def find(self, user_id: str):
        self.calls.append(("find", user_id))
        self._maybe_fail()
        return "present" if user_id in self.identities else "absent"

    async def delete(self, user_id: str):
        self.calls.append(("delete", user_id))
        self._maybe_fail()
        if user_id not in self.identities:
            return "absent"
        if self.keep_after_delete:
            self.keep_after_delete -= 1
        else:
            self.identities.discard(user_id)
        return "deleted"


def enable_deletion(monkeypatch, tmp_path, provider=None):
    """Settings for a server that can delete accounts: a private ledger, a confirmed backup horizon, and the
    provider double (no secret key, since the double makes no request). As an operator would before the first
    start, the ledger is initialised (`ledger init`, in a folder that isn't a mount, as development allows) and
    the database bound to it, when the app starts and finds no binding."""
    folder = tmp_path / "ledger"
    folder.mkdir(mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    path = folder / "deletions.log"
    monkeypatch.setattr(settings, "account_deletion_ledger_path", str(path))
    monkeypatch.setattr(settings, "account_deletion_backup_days", 30)
    provider = provider or FakeProvider()
    monkeypatch.setattr(deletion, "provider", provider)
    original = LedgerGuard.startup

    async def startup_with_ledger(self, **options):
        if await load_binding() is None and not path.exists():
            await ledger_admin.initialise("test-deployment", str(path), require_mount=False)
        return await original(self, **options)
    monkeypatch.setattr(LedgerGuard, "startup", startup_with_ledger)
    return provider


def bind_ledger_now(client) -> None:
    """For a test that enables deletion after its app started: initialise and verify the ledger now."""
    from app.services.ledger_guard import guard
    client.portal.call(guard.startup)


def identity(user_id: str) -> str:
    return user_id.partition(":")[2]
