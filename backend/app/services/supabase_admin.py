"""Deleting an account's Supabase sign-in identity with the Auth admin API, from the backend only.

The secret key (`SUPABASE_SECRET_KEY`) is sent only to the configured HTTPS Supabase URL, never logged,
never returned and never sent to the browser. Every call has the Supabase timeout and no redirects. Only an
exact answer counts:

* `find`: "present" when the user returned has exactly the expected ID, "absent" on Supabase's
  `user_not_found` error. A user with another ID is a mismatch, never deleted.
* `delete`: a hard delete (`should_soft_delete: false`), "deleted" on 200 or 204 and "absent" on
  `user_not_found`. The deletion stage is then confirmed separately by `find` returning "absent".

Anything else (a timeout, a network error, 401, 403, 429, a 5xx, a 404 that isn't `user_not_found`, a body
that can't be read) raises ProviderUncertain: nothing is assumed, and the worker tries again later.
Not yet run against a live Supabase project (docs/SETTINGS_PRIVACY.md#production-configuration).
"""
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from app.config import settings


class ProviderUncertain(Exception):
    """The provider's answer didn't settle the question. `reason` is a short code, safe to log and store."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def configured() -> bool:
    url = urlsplit(settings.supabase_url)
    return bool(settings.supabase_secret_key.get_secret_value()) and url.scheme == "https" and bool(url.hostname)


def _not_found(response: httpx.Response) -> bool:
    if response.status_code != 404:
        return False
    try:
        body = response.json()
    except ValueError:
        return False
    return isinstance(body, dict) and (body.get("error_code") == "user_not_found" or body.get("msg") == "User not found")


class SupabaseAdmin:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self.transport = transport

    def configured(self) -> bool:
        return configured()

    def _client(self) -> httpx.AsyncClient:
        if not configured():
            raise ProviderUncertain("provider_not_configured")
        key = settings.supabase_secret_key.get_secret_value()
        return httpx.AsyncClient(base_url=settings.supabase_url.rstrip("/"), transport=self.transport,
                                 timeout=settings.supabase_timeout_seconds, follow_redirects=False,
                                 headers={"apikey": key, "Authorization": f"Bearer {key}"})

    async def _send(self, method: str, user_id: str, **options) -> httpx.Response:
        path = f"/auth/v1/admin/users/{UUID(user_id)}"
        try:
            async with self._client() as client:
                return await client.request(method, path, **options)
        except httpx.TimeoutException:
            raise ProviderUncertain("provider_timeout") from None
        except httpx.HTTPError:
            raise ProviderUncertain("provider_network") from None

    async def find(self, user_id: str) -> Literal["present", "absent"]:
        response = await self._send("GET", user_id)
        if _not_found(response):
            return "absent"
        if response.status_code != 200:
            raise ProviderUncertain(f"provider_http_{response.status_code}")
        try:
            body = response.json()
        except ValueError:
            raise ProviderUncertain("provider_body") from None
        if not isinstance(body, dict) or not isinstance(body.get("id"), str):
            raise ProviderUncertain("provider_body")
        if body["id"] != str(UUID(user_id)):
            raise ProviderUncertain("provider_identity_mismatch")
        return "present"

    async def delete(self, user_id: str) -> Literal["deleted", "absent"]:
        response = await self._send("DELETE", user_id, json={"should_soft_delete": False})
        if _not_found(response):
            return "absent"
        if response.status_code in (200, 204):
            return "deleted"
        raise ProviderUncertain(f"provider_http_{response.status_code}")
