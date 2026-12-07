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
