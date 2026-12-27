"""The beta's minimum age (MINIMUM_AGE, docs/DEPLOYMENT.md#beta-access): a younger profile can't be saved, and no
companion answers an account without a saved age at least that high. Settings, export and deletion stay open.
Development's default of 1 changes nothing. Offline, scripted models only."""
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.db import session
from app.db.models import UsageEvent

ADULT = {"preferred_name": "Asha", "age": 18, "preferred_language": "english"}
SEVENTEEN = {"preferred_name": "Asha", "age": 17, "preferred_language": "english"}
REFUSED = "JoySide AI is for people aged 18 and over."


@pytest.fixture
def adults_only(monkeypatch):
    monkeypatch.setattr(settings, "minimum_age", 18)


def chat(client, persona="friend"):
    return client.post("/chat", json={"persona": persona, "message": "Hello", "turn_id": uuid4().hex})


def usage_rows(client) -> int:
    async def count():
        async with session.SessionLocal() as db:
            return await db.scalar(select(func.count()).select_from(UsageEvent))
    return client.portal.call(count)


def test_a_profile_under_the_minimum_age_is_refused(local_client, adults_only):
    with local_client() as client:
        refused = client.put("/profile", json=SEVENTEEN)
        assert refused.status_code == 422
        assert refused.json()["code"] == "age_below_minimum" and refused.json()["detail"] == REFUSED
        assert client.get("/profile").json() is None, "nothing was saved"
        assert client.put("/profile", json=ADULT).status_code == 200


def test_no_companion_answers_without_a_saved_age_and_nothing_is_spent(local_client, fake_models, adults_only):
    with local_client() as client:
        for persona in ("friend", "counsellor"):
            refused = chat(client, persona)
            assert refused.status_code == 403 and refused.json()["code"] == "age_below_minimum"
        assert client.get("/memories", params={"persona": "friend"}).status_code == 403
        assert not fake_models["chat"].invoke.called and not fake_models["guard"].invoke.called
        assert usage_rows(client) == 0
        # Settings stay open: the account can still read its profile and session.
        assert client.get("/profile").status_code == 200 and client.get("/auth/me").status_code == 200
        assert client.put("/profile", json=ADULT).status_code == 200
        assert chat(client).status_code == 200


def test_raising_the_minimum_later_stops_a_younger_saved_profile(local_client, fake_models, monkeypatch):
    with local_client() as client:
        assert client.put("/profile", json={**SEVENTEEN, "age": 16}).status_code == 200
        assert chat(client).status_code == 200, "a minimum of 1 changes nothing"
        monkeypatch.setattr(settings, "minimum_age", 18)
        refused = chat(client)
        assert refused.status_code == 403 and refused.json()["code"] == "age_below_minimum"
        assert client.get("/profile").json()["age"] == 16, "their data is still theirs to see, export or delete"
