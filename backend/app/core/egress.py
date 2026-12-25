"""What this process may send to other machines. Checked before a request leaves, so nothing refused is sent.

1. Always: no request goes to Groq or ElevenLabs while that provider's API key is empty. An empty key
   doesn't stop their SDKs from sending: on 23 December a scratch server with no key most likely sent
   test messages to Groq (docs/HANDOFF.md). A server with its keys set is unaffected.
   Nothing goes to ElevenLabs either while speech is switched off (`TTS_ENABLED`), key or not.
2. Offline mode (`SAATHI_OFFLINE=1`): nothing leaves this machine. Only loopback hosts and Unix sockets
   are allowed. The tests, `scripts/offline_server.py` and every process they start inherit it through
   the environment, and live evaluations refuse to start while it is set.

httpx is checked in its transports, so every SDK built on it (Groq, langchain-groq, ElevenLabs) and every
retry is stopped before a connection is opened. In offline mode, socket connections and name lookups are
checked as well, for anything that doesn't use httpx. A refusal is logged with the host only.
"""
import logging
import os
import socket
from collections.abc import Callable

import httpx

OFFLINE_ENV = "SAATHI_OFFLINE"
LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1"})
PROVIDER_KEYS = {"api.groq.com": "groq_api_key", "api.elevenlabs.io": "elevenlabs_api_key"}
SPEECH_HOST = "api.elevenlabs.io"

logger = logging.getLogger(__name__)
observer: Callable[[str], None] | None = None   # tests are told about every refused host
_installed = False


class Refused(httpx.ConnectError):
    """An httpx request stopped before it was sent."""


class RefusedConnection(ConnectionRefusedError):
    """A socket connection or name lookup stopped in offline mode."""


def offline() -> bool:
    # Fails closed: a value that isn't an explicit "off" (a typo, say) still means offline.
    return os.environ.get(OFFLINE_ENV, "").strip().lower() not in ("", "0", "false", "no", "off")


def local(host: str | None) -> bool:
    return not host or host in LOOPBACK or host.startswith("127.")


def refusal(host: str) -> str | None:
    """Why a request to `host` may not be sent, or None if it may."""
    host = host.lower().rstrip(".")
    if offline() and not local(host):
        return f"{OFFLINE_ENV} is set: nothing may leave this machine"
    if setting := PROVIDER_KEYS.get(host):
        from app.config import settings
        if not getattr(settings, setting):
            return f"{setting.upper()} is empty"
        if host == SPEECH_HOST and not settings.tts_enabled:
            return "TTS_ENABLED is off"
    return None


def _refused(host: str, reason: str) -> None:
    if observer:
        observer(host)
    try:
        from app.core.logging import log_event
        log_event(logger, "egress_refused", level=logging.WARNING, host=host, reason=reason)
    except Exception:
        logger.warning("egress_refused host=%s", host)


def check(request: httpx.Request) -> None:
    host = request.url.host
    if reason := refusal(host):
        _refused(host, reason)
        raise Refused(f"request to {host} not sent: {reason}", request=request)


def _socket_host(args: tuple) -> str | None:
    # getaddrinfo(host, port, ...) or sock.connect((host, port, ...)); a Unix socket's address is a string.
    target = args[1] if args and isinstance(args[0], socket.socket) else args
    host = target[0] if isinstance(target, tuple) and target else None
    return host.decode() if isinstance(host, bytes) else host


def _guard_socket(real):
    def call(*args, **kwargs):
        host = _socket_host(args)
        if offline() and not local(host):
            _refused(str(host), f"{OFFLINE_ENV} is set")
            raise RefusedConnection(f"connection to {host} not made: {OFFLINE_ENV} is set")
        return real(*args, **kwargs)
    call.__wrapped__ = real
    return call


def install() -> None:
    """Install the checks once per process. The socket checks are added only in offline mode."""
    global _installed
    if _installed:
        return
    _installed = True
    sync_send = httpx.HTTPTransport.handle_request
    async_send = httpx.AsyncHTTPTransport.handle_async_request

    def handle_request(transport, request):
        check(request)
        return sync_send(transport, request)

    async def handle_async_request(transport, request):
        check(request)
        return await async_send(transport, request)

    httpx.HTTPTransport.handle_request = handle_request
    httpx.AsyncHTTPTransport.handle_async_request = handle_async_request
    if offline():
        for owner, name in ((socket, "getaddrinfo"), (socket.socket, "connect"), (socket.socket, "connect_ex")):
            setattr(owner, name, _guard_socket(getattr(owner, name)))


def require_online(what: str) -> None:
    """For a deliberate live run: stop at once rather than fail request by request in offline mode."""
    if offline():
        raise SystemExit(f"{OFFLINE_ENV} is set, so {what} can't reach any provider. "
                         f"Unset it only for a run that has been approved.")
