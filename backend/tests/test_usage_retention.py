"""Per-message usage records keep companion, length and time for USAGE_RETENTION_DAYS, and no crisis flag."""
from datetime import timedelta

from sqlalchemy import select

from app.config import settings
from app.db import session
from app.db.models import ProviderUsage, UsageEvent, utcnow
from app.services import usage as usage_service

TURN = "6a1e2b3c-4d5e-4f60-8a7b-9c0d1e2f3a4b"


def rows(client, statement):
    async def read():
        async with session.SessionLocal() as db:
            return (await db.execute(statement)).all()
    return client.portal.call(read)


def test_a_crisis_message_is_counted_without_recording_that_it_was_one(local_client, fake_models):
    with local_client() as client:
        reply = client.post("/chat", json={"persona": "friend", "message": "I want to die", "turn_id": TURN})
        assert reply.status_code == 200 and reply.json()["crisis"] is True
        assert rows(client, select(UsageEvent.persona, UsageEvent.crisis)) == [("friend", False)]


def test_startup_pruning_removes_old_usage_records_and_clears_old_crisis_flags(local_client, monkeypatch):
    monkeypatch.setattr(settings, "usage_retention_days", 90)
    now = utcnow()
    with local_client() as client:
        async def seed():
            async with session.SessionLocal() as db:
                db.add_all([
                    UsageEvent(user_id="integration-user", persona="friend", message_chars=5, crisis=True,
                               created_at=now - timedelta(days=91)),
                    UsageEvent(user_id="integration-user", persona="friend", message_chars=6, crisis=True,
                               created_at=now - timedelta(days=89)),
                    UsageEvent(user_id="other-user", persona="maa", message_chars=7, created_at=now - timedelta(days=1)),
                    ProviderUsage(user_id="*", usage_date=(now - timedelta(days=1)).date(), provider="groq",
                                  metric="chat_turns", quantity=3),
                ])
                await db.commit()

        async def prune():
            async with session.SessionLocal() as db:
                return await usage_service.prune_expired(db)

        client.portal.call(seed)
        assert client.portal.call(prune) == 1
        kept = rows(client, select(UsageEvent.user_id, UsageEvent.message_chars, UsageEvent.crisis).order_by(UsageEvent.id))
        assert kept == [("integration-user", 6, False), ("other-user", 7, False)]
        assert rows(client, select(ProviderUsage.user_id, ProviderUsage.quantity)) == [("*", 3)], \
            "recent global budget totals are kept"
