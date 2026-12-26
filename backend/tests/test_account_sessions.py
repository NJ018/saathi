"""Recent email-code confirmation and sign-in sessions (S11, S12)."""
import asyncio
import json
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select, text

from app.api import auth
from app.core.limits import limiter
from app.db import session
from app.db.models import AuthSession, utcnow
from app.repositories import sessions as repository
from app.services import sessions as service

EMAIL = "saathi-test@gmail.com"
USER_ID = "c712844a-fed7-4a55-b630-fe11b6fc8b72"
OTHER_PROVIDER_USER = "0b1c2d3e-4f50-4a6b-8c7d-9e0f1a2b3c4d"
ACCOUNT = f"supabase:{USER_ID}"
CODE = "012345"
CHROME_MAC = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")


@pytest.fixture
def mail_provider(monkeypatch):
    monkeypatch.setattr(auth.settings, "supabase_url", "https://saathi.example.com")
    monkeypatch.setattr(auth.settings, "supabase_publishable_key", "test-publishable-key")
    state = {"calls": [], "user": USER_ID, "email": EMAIL}
    async_client = httpx.AsyncClient

    def reply(request):
        payload = json.loads(request.content)
        state["calls"].append((request.url.path, payload))
        if request.url.path == "/auth/v1/otp":
            return httpx.Response(200, json={})
        if payload["token"] != CODE:
            return httpx.Response(403, json={"message": "private provider information"})
        return httpx.Response(200, json={"user": {"id": state["user"], "email": state["email"]},
                                         "access_token": "provider-only-token"})

    monkeypatch.setattr(auth.httpx, "AsyncClient", lambda **opts: async_client(transport=httpx.MockTransport(reply), **opts))
    return state


def sign_in(client):
    """Sign in through the email code, as a browser would, and return the cookie."""
    assert client.post("/auth/request-code", json={"email": EMAIL}).status_code == 200
    assert client.post("/auth/verify-code", json={"email": EMAIL, "code": CODE},
                       headers={"User-Agent": CHROME_MAC}).status_code == 200
    return client.cookies[auth.cookie_name()]


def use(client, token):
    """Switch the browser to another session's cookie."""
    client.cookies.clear()
    client.cookies.set(auth.cookie_name(), token)


def run_sql(client, statement, **values):
    async def execute():
        async with session.engine.begin() as connection:
            return (await connection.execute(text(statement), values)).all() if statement.lstrip().upper().startswith("SELECT") \
                else (await connection.execute(text(statement), values))
    return client.portal.call(execute)


def confirm(client, purpose="sessions"):
    assert client.post("/auth/recent/request", json={"purpose": purpose}).status_code == 200
    granted = client.post("/auth/recent/verify", json={"purpose": purpose, "code": CODE})
    assert granted.status_code == 200, granted.text
    return granted.json()


def test_sessions_list_shows_safe_details_and_unknown_for_older_sessions(local_client, mail_provider, sign_in_test_account):
    with local_client(user_id=None) as client:
        token = sign_in(client)
        # A session from before session details were kept.
        client.cookies.clear()
        sign_in_test_account(client, ACCOUNT)
        use(client, token)
        listed = client.get("/auth/sessions")
        assert listed.status_code == 200 and listed.headers["cache-control"] == "no-store"
        sessions = listed.json()["sessions"]
        assert [item["current"] for item in sessions] == [True, False]
        current, older = sessions
        assert current["client"] == "Chrome on macOS" and current["created_at"] and current["last_seen_at"]
        assert older["client"] is None and older["created_at"] is None
        assert len(current["id"]) == 24 and current["id"] != older["id"]
        hashes = [row[0] for row in run_sql(client, "SELECT token_hash FROM auth_sessions")]
        assert all(secret not in listed.text for secret in [token, *hashes]), "no token or hash is ever shown"
        assert CHROME_MAC not in listed.text


def test_last_seen_is_recorded_at_most_hourly(local_client):
    with local_client() as client:
        two_hours_ago = (utcnow() - timedelta(hours=2)).replace(tzinfo=None).isoformat(sep=" ")
        run_sql(client, "UPDATE auth_sessions SET last_seen_at = :at", at=two_hours_ago)
        assert client.get("/auth/me").status_code == 200
        first = run_sql(client, "SELECT last_seen_at FROM auth_sessions")[0][0]
        assert str(first) > str(two_hours_ago)
        assert client.get("/auth/me").status_code == 200
        assert run_sql(client, "SELECT last_seen_at FROM auth_sessions")[0][0] == first


def test_a_confirmation_uses_the_accounts_own_email_and_provider_user(local_client, mail_provider):
    with local_client(user_id=None) as client:
        sign_in(client)
        mail_provider["calls"].clear()
        assert client.post("/auth/sessions/revoke-others").json()["code"] == "recent_auth_required"
        assert client.post("/auth/recent/request", json={"purpose": "sessions"}).status_code == 200
        assert mail_provider["calls"] == [("/auth/v1/otp", {"email": EMAIL, "create_user": False})], \
            "a confirmation never creates a provider account"

        wrong = client.post("/auth/recent/verify", json={"purpose": "sessions", "code": "999999"})
        assert wrong.status_code == 400 and "private provider information" not in wrong.text
        mail_provider["user"] = OTHER_PROVIDER_USER
        assert client.post("/auth/recent/verify", json={"purpose": "sessions", "code": CODE}).status_code == 400, \
            "a code for another provider user with the same address isn't accepted"
        assert client.post("/auth/sessions/revoke-others").status_code == 403

        mail_provider["user"] = USER_ID
        assert confirm(client) == {"purpose": "sessions", "valid_for": 600}
        assert client.post("/auth/sessions/revoke-others").status_code == 200
        stretched = client.post("/auth/recent/verify", json={"purpose": "sessions", "code": CODE, "valid_for": 99999})
        assert stretched.json()["valid_for"] == 600, "the client can't choose how long a confirmation lasts"
        assert client.post("/auth/recent/verify", json={"purpose": "anything", "code": CODE}).status_code == 422


def test_a_confirmation_is_bound_to_its_session_purpose_and_ten_minutes(local_client, mail_provider):
    with local_client(user_id=None) as client:
        first = sign_in(client)
        client.cookies.clear()
        second = sign_in(client)
        confirm(client, "export")
        assert client.post("/auth/sessions/revoke-others").status_code == 403, "an export confirmation can't end sessions"
        confirm(client, "sessions")
        use(client, first)
        assert client.post("/auth/sessions/revoke-others").status_code == 403, "another session's confirmation doesn't count"
        use(client, second)
        eleven_minutes_ago = (utcnow() - timedelta(minutes=11)).replace(tzinfo=None).isoformat(sep=" ")
        run_sql(client, "UPDATE auth_sessions SET recent_auth_at = :at WHERE recent_auth_at IS NOT NULL", at=eleven_minutes_ago)
        assert client.post("/auth/sessions/revoke-others").status_code == 403, "older than ten minutes by the server's clock"


def test_revoked_sessions_stop_working_and_other_accounts_keep_theirs(local_client, mail_provider, sign_in_test_account):
    with local_client(user_id=None) as client:
        old = sign_in(client)
        client.cookies.clear()
        sign_in_test_account(client, "supabase:other-account")
        others = client.cookies[auth.cookie_name()]
        client.cookies.clear()
        current = sign_in(client)
        listed = client.get("/auth/sessions").json()["sessions"]
        old_handle = next(item["id"] for item in listed if not item["current"])
        current_handle = next(item["id"] for item in listed if item["current"])

        assert client.delete(f"/auth/sessions/{old_handle}").status_code == 403
        confirm(client)
        assert client.delete(f"/auth/sessions/{current_handle}").status_code == 409
        assert client.delete("/auth/sessions/000000000000000000000000").status_code == 404
        assert client.delete(f"/auth/sessions/{old_handle}").status_code == 200
        assert client.delete(f"/auth/sessions/{old_handle}").status_code == 404

        use(client, old)
        assert client.get("/auth/me").status_code == 401, "a revoked session can't be used"
        assert client.get("/profile").status_code == 401
        use(client, others)
        assert client.get("/auth/me").json()["id"] == "supabase:other-account"
        other_handle = client.get("/auth/sessions").json()["sessions"][0]["id"]

        use(client, current)
        assert client.delete(f"/auth/sessions/{other_handle}").status_code == 404, "another account's session can't be named"
        logout = client.post("/auth/logout-all")
        assert logout.status_code == 200 and logout.json() == {"revoked": 1}
        assert "Max-Age=0" in logout.headers["set-cookie"]
        use(client, current)
        assert client.get("/auth/me").status_code == 401
        use(client, others)
        assert client.get("/auth/me").status_code == 200, "other accounts are untouched"


def test_confirmation_needs_an_email_account_and_is_rate_limited(local_client, mail_provider, monkeypatch):
    monkeypatch.setattr(auth.settings, "rate_limits_enabled", True)
    monkeypatch.setattr(auth.settings, "rate_limit_recent_auth_account", "2/hour")
    monkeypatch.setattr(auth.settings, "rate_limit_otp_email", "50/hour")
    limiter.reset()
    try:
        with local_client() as client:
            assert client.post("/auth/recent/request", json={"purpose": "export"}).status_code == 409
            assert not mail_provider["calls"], "an account that didn't come from email sign-in is never sent a code"
        with local_client(user_id=None) as client:
            sign_in(client)
            limiter.reset()
            codes = [client.post("/auth/recent/request", json={"purpose": "export"}).status_code for _ in range(3)]
            assert codes == [200, 200, 429]
    finally:
        limiter.reset()


def test_a_single_use_confirmation_is_used_once_even_by_requests_at_once(local_client):
    with local_client(user_id=None) as client:
        async def race():
            async with session.SessionLocal() as db:
                db.add(AuthSession(token_hash="a" * 64, user_id=ACCOUNT, email=EMAIL, expires_at=utcnow() + timedelta(days=1)))
                await db.commit()
            async with session.SessionLocal() as db:
                assert await repository.grant(db, "a" * 64, ACCOUNT, "delete_account", utcnow())
                assert not await repository.grant(db, "a" * 64, "supabase:someone-else", "delete_account", utcnow())
                await db.commit()

            async def use():
                async with session.SessionLocal() as db:
                    used = await repository.consume(db, "a" * 64, ACCOUNT, "delete_account", utcnow() - service.recent_window())
                    await db.commit()
                    return used

            results = await asyncio.gather(*(use() for _ in range(8)))
            async with session.SessionLocal() as db:
                row = await db.scalar(select(AuthSession).where(AuthSession.token_hash == "a" * 64))
            return results, row.recent_auth_at, row.recent_auth_purpose

        results, at, purpose = client.portal.call(race)
        assert results.count(True) == 1 and results.count(False) == 7
        assert at is None and purpose is None


@pytest.mark.parametrize(("agent", "label"), [
    (CHROME_MAC, "Chrome on macOS"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1", "Safari on iPhone"),
    ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36", "Chrome on Android"),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0", "Edge on Windows"),
    ("Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0", "Firefox on Linux"),
    ("curl/8.7.1", None),
    (None, None),
])
def test_browser_labels_are_coarse(agent, label):
    assert service.client_label(agent) == label
