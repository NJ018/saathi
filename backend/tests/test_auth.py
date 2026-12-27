import json

import httpx
import pytest
from sqlalchemy import text

from app.api import auth
from app.db import session

EMAIL = "saathi-test@gmail.com"
USER_ID = "c712844a-fed7-4a55-b630-fe11b6fc8b72"
CODE = "012345"


@pytest.fixture
def mail_provider(monkeypatch):
    monkeypatch.setattr(auth.settings, "supabase_url", "https://saathi.example.com")
    monkeypatch.setattr(auth.settings, "supabase_publishable_key", "test-publishable-key")
    calls = []
    async_client = httpx.AsyncClient

    def reply(request):
        assert request.headers["apikey"] == "test-publishable-key"
        payload = json.loads(request.content)
        calls.append((request.url.path, payload))
        if request.url.path == "/auth/v1/otp":
            return httpx.Response(200, json={})
        if payload["token"] != CODE:
            return httpx.Response(403, json={"message": "private provider information"})
        return httpx.Response(200, json={
            "user": {"id": USER_ID, "email": EMAIL}, "access_token": "provider-only-token",
        })

    monkeypatch.setattr(auth.httpx, "AsyncClient", lambda **opts: async_client(
        transport=httpx.MockTransport(reply), **opts,
    ))
    return calls


def test_otp_sign_in_persists_and_logout_revokes_the_cookie(local_client, mail_provider):
    with local_client(user_id=None) as client:
        assert client.get("/auth/me").status_code == 401
        assert client.post("/auth/request-code", json={"email": EMAIL.upper()}).status_code == 200
        wrong = client.post("/auth/verify-code", json={"email": EMAIL, "code": "111111"})
        assert wrong.status_code == 400
        assert "private provider information" not in wrong.text
        assert client.get("/auth/me").status_code == 401
        verified = client.post("/auth/verify-code", json={"email": EMAIL, "code": CODE})
        assert verified.status_code == 200
        assert verified.headers["cache-control"] == "no-store"
        assert verified.json() == {"id": f"supabase:{USER_ID}", "email": EMAIL}
        cookie_header = verified.headers["set-cookie"]
        assert all(flag in cookie_header for flag in ("HttpOnly", "Secure", "SameSite=lax", "Max-Age=2592000"))
        name = auth.cookie_name()
        token = client.cookies[name]
        assert client.get("/auth/me").json() == verified.json()

    with local_client(user_id=None) as client:
        client.cookies.set(name, token)
        assert client.get("/auth/me").status_code == 200
        assert client.post("/auth/logout").status_code == 200
        client.cookies.clear()
        client.cookies.set(name, token)
        assert client.get("/auth/me").status_code == 401

    assert mail_provider[0] == ("/auth/v1/otp", {"email": EMAIL, "create_user": True})
    assert mail_provider[-1] == ("/auth/v1/verify", {"email": EMAIL, "token": CODE, "type": "email"})


def test_private_routes_require_a_session_and_reject_other_origins(local_client, mail_provider):
    with local_client(user_id=None) as client:
        assert client.get("/personas").status_code == 200
        assert client.post("/chat", json={"user_id": "spoof", "persona": "friend", "message": "hi"}).status_code == 401
        assert client.post("/chat/voice", data={"persona": "friend"},
                           files={"audio": ("note.webm", b"audio", "audio/webm")}).status_code == 401
        assert client.get("/memories", params={"persona": "friend"}).status_code == 401
        assert client.post("/auth/request-code", json={"email": EMAIL},
                           headers={"Origin": "https://untrusted.example"}).status_code == 403
        assert not mail_provider
        assert client.post("/auth/verify-code", json={"email": EMAIL, "code": CODE}).status_code == 200
        assert client.post("/auth/logout", headers={"Origin": "https://untrusted.example"}).status_code == 403
        assert client.get("/auth/me", headers={"X-Saathi-Account": "stale-account"}).status_code == 401
        assert client.get("/auth/me").status_code == 200


def test_expired_sessions_and_unconfigured_email_are_handled(local_client, monkeypatch):
    monkeypatch.setattr(auth.settings, "supabase_url", "")
    with local_client() as client:
        async def expire():
            async with session.engine.begin() as conn:
                await conn.execute(text("UPDATE auth_sessions SET expires_at = '2000-01-01 00:00:00'"))

        client.portal.call(expire)
        assert client.get("/auth/me").status_code == 401
        assert client.post("/auth/request-code", json={"email": EMAIL}).status_code == 503
        assert client.get("/health").status_code == 200


# --- Invite-only sign-in (AUTH_SIGNUPS=invite) ---------------------------------------------------------------

INVITED = "invited@example.test"


def not_sent(caplog) -> list[str]:
    """Reasons logged for codes not sent, after checking no record of them holds an address."""
    records = [record for record in caplog.records if record.getMessage() == "sign_in_code_not_sent"]
    assert all("@" not in str(vars(record)) for record in records)
    return [record.event_fields["reason"] for record in records]


@pytest.fixture
def invite_provider(monkeypatch):
    """Supabase as it answers `create_user: false`: a code for an existing account, `otp_disabled` otherwise.
    `answers` overrides the answer for an address."""
    monkeypatch.setattr(auth.settings, "supabase_url", "https://saathi.example.com")
    monkeypatch.setattr(auth.settings, "supabase_publishable_key", "test-publishable-key")
    monkeypatch.setattr(auth.settings, "auth_signups", "invite")
    calls, answers = [], {}
    async_client = httpx.AsyncClient

    def reply(request):
        payload = json.loads(request.content)
        calls.append(payload)
        if payload["email"] in answers:
            return answers[payload["email"]]
        if payload["email"] == INVITED:
            return httpx.Response(200, json={})
        return httpx.Response(422, json={"code": 422, "error_code": "otp_disabled", "msg": "Signups not allowed for otp"})

    monkeypatch.setattr(auth.httpx, "AsyncClient", lambda **opts: async_client(
        transport=httpx.MockTransport(reply), **opts,
    ))
    return calls, answers


def test_invite_only_sign_in_never_creates_an_account_and_answers_every_address_alike(local_client, invite_provider, caplog):
    calls, _ = invite_provider
    caplog.set_level("INFO")
    with local_client(user_id=None) as client:
        invited = client.post("/auth/request-code", json={"email": INVITED})
        stranger = client.post("/auth/request-code", json={"email": "stranger@example.test"})
    assert [call["create_user"] for call in calls] == [False, False]
    assert invited.status_code == stranger.status_code == 200
    assert invited.json() == stranger.json() == {"ok": True}
    assert not_sent(caplog) == ["no_account"]


def test_invite_only_hides_supabases_per_address_limit_but_not_an_outage(local_client, invite_provider, caplog):
    """A 429 for one address would show the address has an account (only those are sent emails), so it answers
    like the rest; it is logged for the operator. Other failures still say sign-in is unavailable."""
    _, answers = invite_provider
    answers[INVITED] = httpx.Response(429, json={"error_code": "over_email_send_rate_limit", "msg": "private"})
    answers["broken@example.test"] = httpx.Response(500, json={"msg": "private provider information"})
    caplog.set_level("INFO")
    with local_client(user_id=None) as client:
        limited = client.post("/auth/request-code", json={"email": INVITED})
        broken = client.post("/auth/request-code", json={"email": "broken@example.test"})
    assert limited.status_code == 200 and limited.json() == {"ok": True}
    assert not_sent(caplog) == ["provider_rate_limited"]
    assert broken.status_code == 503 and "private" not in broken.text


def test_open_sign_ups_still_create_an_account_on_first_sign_in(local_client, mail_provider, monkeypatch):
    monkeypatch.setattr(auth.settings, "auth_signups", "open")
    with local_client(user_id=None) as client:
        assert client.post("/auth/request-code", json={"email": EMAIL}).status_code == 200
    assert mail_provider[0] == ("/auth/v1/otp", {"email": EMAIL, "create_user": True})
