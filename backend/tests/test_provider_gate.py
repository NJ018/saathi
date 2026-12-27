"""The cap on requests calling a provider at once (app.services.provider_gate, PROVIDER_MAX_CONCURRENCY): requests
beyond it wait, then answer 503 `busy` with their budget given back; the local crisis reply never waits.
Offline, scripted models only."""
import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.config import settings
from app.db import session
from app.db.models import ProviderUsage
from app.services import provider_gate


def run(coroutine):
    return asyncio.run(coroutine)


def test_requests_beyond_the_cap_wait_for_a_place(monkeypatch):
    monkeypatch.setattr(settings, "provider_max_concurrency", 2)
    monkeypatch.setattr(settings, "provider_queue_seconds", 5)

    async def scenario():
        running, peak, release = [0], [0], asyncio.Event()

        async def call():
            async with provider_gate.provider_slot("chat"):
                running[0] += 1
                peak[0] = max(peak[0], running[0])
                await release.wait()
                running[0] -= 1

        tasks = [asyncio.create_task(call()) for _ in range(5)]
        await asyncio.sleep(0.05)
        assert provider_gate.snapshot() | {"busy_refusals": 0} == {"limit": 2, "active": 2, "waiting": 3,
                                                                    "busy_refusals": 0}
        release.set()
        await asyncio.gather(*tasks)
        assert peak[0] == 2
        assert provider_gate.snapshot()["active"] == provider_gate.snapshot()["waiting"] == 0

    run(scenario())


def test_a_request_that_cant_get_a_place_in_time_is_refused_as_busy(monkeypatch):
    monkeypatch.setattr(settings, "provider_max_concurrency", 1)
    monkeypatch.setattr(settings, "provider_queue_seconds", 0.05)

    async def scenario():
        held, release = asyncio.Event(), asyncio.Event()

        async def hold():
            async with provider_gate.provider_slot("chat"):
                held.set()
                await release.wait()

        holder = asyncio.create_task(hold())
        await held.wait()
        with pytest.raises(provider_gate.ProviderBusyError) as refused:
            async with provider_gate.provider_slot("story"):
                pytest.fail("never reached")
        assert refused.value.status_code == 503 and refused.value.code == "busy"
        assert refused.value.headers == {"Retry-After": str(provider_gate.RETRY_AFTER_SECONDS)}
        assert provider_gate.snapshot() == {"limit": 1, "active": 1, "waiting": 0, "busy_refusals": 1}
        release.set()
        await holder
        async with provider_gate.provider_slot("chat"):          # the place is free again
            pass

    run(scenario())


def test_a_cancelled_wait_gives_its_place_in_the_queue_back(monkeypatch):
    monkeypatch.setattr(settings, "provider_max_concurrency", 1)
    monkeypatch.setattr(settings, "provider_queue_seconds", 5)

    async def scenario():
        release = asyncio.Event()

        async def hold():
            async with provider_gate.provider_slot("chat"):
                await release.wait()

        holder = asyncio.create_task(hold())
        await asyncio.sleep(0.01)
        waiter = asyncio.create_task(hold())
        await asyncio.sleep(0.01)
        assert provider_gate.snapshot()["waiting"] == 1
        waiter.cancel()                                          # the client went away
        await asyncio.gather(waiter, return_exceptions=True)
        assert provider_gate.snapshot()["waiting"] == 0
        release.set()
        await holder
        assert provider_gate.snapshot()["active"] == 0

    run(scenario())


@pytest.fixture
def every_place_taken(monkeypatch):
    monkeypatch.setattr(settings, "provider_queue_seconds", 0)
    monkeypatch.setattr(provider_gate, "_has_room", lambda gate: False)


def reserved_turns(client) -> int:
    async def total():
        async with session.SessionLocal() as db:
            rows = (await db.scalars(select(ProviderUsage).where(ProviderUsage.metric == "chat_turns"))).all()
            return sum(row.quantity for row in rows)
    return client.portal.call(total)


def test_a_busy_chat_turn_sends_nothing_and_gives_its_budget_back(local_client, fake_models, every_place_taken):
    with local_client() as client:
        busy = client.post("/chat", json={"persona": "friend", "message": "Hello", "turn_id": uuid4().hex})
        assert busy.status_code == 503 and busy.json()["code"] == "busy"
        assert busy.headers["retry-after"] == str(provider_gate.RETRY_AFTER_SECONDS)
        assert not fake_models["chat"].invoke.called and not fake_models["guard"].invoke.called
        assert reserved_turns(client) == 0


def test_the_local_crisis_reply_never_waits_for_a_place(local_client, fake_models, every_place_taken):
    with local_client() as client:
        answer = client.post("/chat", json={"persona": "friend", "message": "I want to die", "turn_id": uuid4().hex})
        assert answer.status_code == 200 and answer.json()["crisis"] is True
