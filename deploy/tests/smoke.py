"""Container smoke test for the production images (docs/DEPLOYMENT.md#local-container-testing).

Run by deploy/tests/run.sh against the isolated saathi-prodtest stack, from the host, with the standard library
only. It talks to https://localhost:8443 through Caddy (verifying Caddy's local certificate authority, which the
script copies out of the stack; nothing is asked to trust it) and drives Docker for the scenarios that stop,
damage or restart containers. Every account is synthetic and every provider is scripted or absent.

Each check prints PASS or FAIL with a short reason; the exit status is the number of failures (0: all passed).
"""
import hashlib
import http.client
import json
import os
import secrets
import ssl
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[1]
COMPOSE = ["docker", "compose", "-f", str(DEPLOY / "compose.test.yaml"), "--project-directory", str(DEPLOY)]
HOST, PORT = "localhost", 8443
ORIGIN = f"https://{HOST}:{PORT}"
NETWORK = "saathi-prodtest_app"
LEDGER_VOLUME = "saathi-prodtest-ledger"
LEDGER_FILE = "/var/lib/saathi/ledger/deletions.log"
APP_CSP = "default-src 'self'; script-src 'self'; style-src 'self'"
failures: list[str] = []
context: ssl.SSLContext | None = None


# --- Helpers ------------------------------------------------------------------------------------------------

def check(name: str, condition: bool, detail: str = "") -> bool:
    print(f"{'PASS' if condition else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not condition else ""),
          flush=True)
    if not condition:
        failures.append(name)
    return condition


def run(*command: str, check_exit: bool = True, timeout: int = 300) -> subprocess.CompletedProcess:
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if check_exit and result.returncode != 0:
        raise RuntimeError(f"{' '.join(command[:6])}… exited {result.returncode}: {result.stderr[-800:]}")
    return result


def compose(*args: str, **kwargs) -> subprocess.CompletedProcess:
    return run(*COMPOSE, *args, **kwargs)


def psql(sql: str) -> str:
    return compose("exec", "-T", "postgres", "psql", "-U", "saathi", "-d", "saathi", "-tAc", sql).stdout.strip()


class Response:
    def __init__(self, status: int, headers: list[tuple[str, str]], body: bytes):
        self.status, self.headers, self.body = status, headers, body

    def header(self, name: str) -> str | None:
        values = self.all(name)
        return values[0] if values else None

    def all(self, name: str) -> list[str]:
        return [value for key, value in self.headers if key.lower() == name.lower()]

    def json(self):
        return json.loads(self.body)

    @property
    def is_html(self) -> bool:
        return (self.header("content-type") or "").startswith("text/html")


def request(method: str, path: str, *, body=None, headers: dict | None = None, cookie: str | None = None,
            origin: bool | str = True, timeout: float = 60) -> Response:
    sent = dict(headers or {})
    if origin:
        sent.setdefault("Origin", ORIGIN if origin is True else origin)
    if cookie:
        sent["Cookie"] = f"__Host-saathi_session={cookie}"
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        sent["Content-Type"] = "application/json"
    connection = http.client.HTTPSConnection(HOST, PORT, context=context, timeout=timeout)
    try:
        connection.request(method, path, body=data, headers=sent)
        answer = connection.getresponse()
        return Response(answer.status, answer.getheaders(), answer.read())
    finally:
        connection.close()


def wait_until(predicate, seconds: float, step: float = 1.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if predicate():
                return True
        except Exception:
            pass
        time.sleep(step)
    return False


def healthy(service: str) -> bool:
    container = compose("ps", "-q", service).stdout.strip()
    if not container:
        return False
    return run("docker", "inspect", "--format", "{{.State.Health.Status}}", container).stdout.strip() == "healthy"


def sign_in(user_id: str) -> str:
    """A session row for a synthetic account, as the repository's browser checks add (Supabase is off here)."""
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    psql("INSERT INTO auth_sessions (token_hash, user_id, email, expires_at, created_at, last_seen_at, client_label) "
         f"VALUES ('{token_hash}', '{user_id}', '{user_id}@example.test', now() + interval '1 day', now(), now(), "
         "'Container smoke test')")
    return token


def backend_env_args() -> list[str]:
    return ["--env-file", str(DEPLOY / "test.env"), "-e", "FORWARDED_ALLOW_IPS=172.30.90.10"]


def one_off_backend(*extra: str, volume: str | None = None, timeout: int = 90) -> subprocess.CompletedProcess:
    """The backend image started on its own on the stack's network: it must refuse, so it exits."""
    command = ["docker", "run", "--rm", "--network", NETWORK, "--read-only", "--tmpfs", "/tmp",
               "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", *backend_env_args(), *extra]
    if volume:
        command += ["-v", f"{volume}:/var/lib/saathi/ledger"]
    return run(*command, "saathi-prodtest-backend", check_exit=False, timeout=timeout)


# --- Checks -------------------------------------------------------------------------------------------------

def images() -> None:
    for image, user in (("saathi-prodtest-backend", "saathi:saathi"), ("saathi-prodtest-web", "caddy-web:caddy-web")):
        found = run("docker", "image", "inspect", "--format", "{{.Config.User}}", image).stdout.strip()
        check(f"{image} runs as an unprivileged user", found == user, found)
    env = run("docker", "image", "inspect", "--format", "{{json .Config.Env}}", "saathi-prodtest-backend").stdout
    check("the backend image's environment holds no secret",
          not any(word in env for word in ("API_KEY=", "SECRET_KEY=", "PASSWORD", "TOKEN=")), env)
    listing = run("docker", "run", "--rm", "--entrypoint", "sh", "saathi-prodtest-backend", "-c",
                  "find /app /opt/stockfish /var/lib/saathi -name '*.db' -o -name '.env*' -o -name 'tests' -type d; "
                  "find /opt/venv -name '*.db' -o -name '.env' -o -name 'conftest.py' -path '*app*'; "
                  "python -c 'import setuptools' 2>/dev/null && echo setuptools-present; "
                  "python -c 'import langchain_google_genai' 2>/dev/null && echo genai-present; true").stdout.strip()
    check("the backend image has no database, environment file, JoySide AI tests or build tools", listing == "", listing)
    bundle = run("docker", "run", "--rm", "--entrypoint", "sh", "saathi-prodtest-web", "-c",
                 "grep -rlE 'gsk_[A-Za-z0-9]{20}|sb_secret_|service_role|SUPABASE_SECRET|scripted-test-key' /srv; "
                 "grep -rl 'fonts.googleapis' /srv; ls /srv/assets | grep -c woff2").stdout.split()
    check("the frontend bundle has no credential and no third-party font", bundle[-1:] != [] and
          bundle[:-1] == [] and int(bundle[-1]) > 0, " ".join(bundle))
    engine = subprocess.run(["docker", "run", "--rm", "-i", "--entrypoint", "/opt/stockfish/stockfish",
                             "saathi-prodtest-backend"], input="uci\nisready\nposition startpos\ngo depth 12\n",
                            capture_output=True, text=True, timeout=60)
    check("real Stockfish searches inside the backend image", "bestmove" in engine.stdout and "uciok" in engine.stdout,
          engine.stdout[-200:])
    check("the image's own defaults are invite-only sign-in and age 18",
          "AUTH_SIGNUPS=invite" in env and "MINIMUM_AGE=18" in env, env)


def routing() -> None:
    home = request("GET", "/", origin=False)
    check("/ is the app's page", home.status == 200 and home.is_html and b'<div id="root">' in home.body)
    check("the app's page has the strict CSP", (home.header("content-security-policy") or "").startswith(APP_CSP),
          home.header("content-security-policy") or "missing")
    check("the app's page is revalidated, not cached", home.header("cache-control") == "no-cache",
          home.header("cache-control") or "missing")
    deep = request("GET", "/settings", origin=False)
    check("an app route (/settings) refreshes to the app's page", deep.status == 200 and deep.body == home.body)
    status_page = request("GET", "/deletion-status.html", origin=False)
    check("the deletion status page is its own page", status_page.status == 200 and status_page.is_html and
          b"Account deletion" in status_page.body and status_page.body != home.body)
    check("the deletion status page sends no referrer and isn't cached",
          status_page.header("referrer-policy") == "no-referrer" and status_page.header("cache-control") == "no-store",
          f"{status_page.header('referrer-policy')} {status_page.header('cache-control')}")
    asset = next(part.split('"')[0] for part in home.body.decode().split('src="')[1:] if part.startswith("/assets/"))
    built = request("GET", asset, origin=False, headers={"Accept-Encoding": "gzip, zstd"})
    check("built files are immutable and compressed", built.status == 200 and
          "immutable" in (built.header("cache-control") or "") and built.header("content-encoding") in ("gzip", "zstd"),
          f"{built.header('cache-control')} {built.header('content-encoding')}")
    missing = request("GET", "/assets/missing-0000.js", origin=False)
    check("a missing built file is a 404, not the app's page", missing.status == 404 and not missing.is_html and
          "immutable" not in (missing.header("cache-control") or ""), str(missing.status))
    for path in ("/api", "/api/", "/api/does-not-exist", "/api/auth/me"):
        answer = request("GET", path, origin=False)
        check(f"{path} is answered by the backend as JSON", answer.status in (401, 404) and not answer.is_html and
              "json" in (answer.header("content-type") or ""), f"{answer.status} {answer.header('content-type')}")
    for path in ("/api/internal/metrics", "/api/openapi.json", "/api/docs", "/api/redoc", "/api/%69nternal/metrics"):
        answer = request("GET", path, origin=False)
        check(f"{path} is not public", answer.status == 404 and not answer.is_html, str(answer.status))
    live = request("GET", "/api/health/live", origin=False)
    check("/api/health/live answers through Caddy", live.status == 200 and live.json() == {"ok": True})
    ready = request("GET", "/api/health/ready", origin=False)
    check("/api/health/ready says ready", ready.status == 200 and ready.json() == {"status": "ready"}, ready.body[:200])
    check("API responses keep the backend's own CSP", live.header("content-security-policy") ==
          "default-src 'none'; frame-ancestors 'none'", live.header("content-security-policy") or "missing")


def headers() -> None:
    home = request("GET", "/", origin=False)
    expected = {"x-content-type-options": "nosniff", "x-frame-options": "DENY", "referrer-policy": "same-origin",
                "cross-origin-opener-policy": "same-origin"}
    for name, value in expected.items():
        check(f"{name}: {value}", home.header(name) == value, home.header(name) or "missing")
    permissions = home.header("permissions-policy") or ""
    check("Permissions-Policy allows the microphone for this site only and nothing else sensitive",
          "microphone=(self)" in permissions and "camera=()" in permissions and "geolocation=()" in permissions,
          permissions)
    check("no Server header names the software", home.header("server") is None and home.header("via") is None,
          f"{home.header('server')} {home.header('via')}")
    check("the test site sends no HSTS (production does: see caddy adapt check)",
          home.header("strict-transport-security") is None)
    api = request("GET", "/api/auth/me", origin=False)
    check("one value per security header on API responses (no duplicates from proxy and backend)",
          all(len(api.all(name)) == 1 for name in ("x-frame-options", "x-content-type-options", "referrer-policy")),
          str([(name, api.all(name)) for name in ("x-frame-options", "referrer-policy")]))
    check("API responses are never cached", api.header("cache-control") == "no-store", api.header("cache-control") or "")
    adapted = run("docker", "run", "--rm", "-e", "SAATHI_DOMAIN=joyside-ai.example.com", "-e",
                  "SAATHI_ACME_EMAIL=operator@example.com", "saathi-prodtest-web", "caddy", "adapt", "--config",
                  "/etc/caddy/Caddyfile", "--adapter", "caddyfile").stdout
    check("the production Caddyfile is valid and sends HSTS", "Strict-Transport-Security" in adapted and
          "max-age=31536000" in adapted and "joyside-ai.example.com" in adapted)


def sessions_and_origin(token: str) -> None:
    me = request("GET", "/api/auth/me", cookie=token, origin=False)
    check("a __Host- session cookie works through Caddy", me.status == 200 and me.json()["id"] == "smoke-user-1",
          f"{me.status} {me.body[:120]}")
    profile = {"preferred_name": "Smoke", "age": 30, "preferred_language": "english"}
    refused = request("PUT", "/api/profile", body=profile, cookie=token, origin="https://evil.example")
    check("a write from another origin is refused", refused.status == 403, str(refused.status))
    without = request("PUT", "/api/profile", body=profile, cookie=token, origin=False)
    check("a write with no Origin is refused", without.status == 403, str(without.status))
    accepted = request("PUT", "/api/profile", body=profile, cookie=token)
    check("a write from the site's own origin is accepted", accepted.status == 200, f"{accepted.status} {accepted.body[:160]}")
    second = sign_in("smoke-user-2")
    out = request("POST", "/api/auth/logout", cookie=second)
    cookie = out.header("set-cookie") or ""
    check("signing out clears a Secure, HttpOnly, SameSite=Lax, host-only cookie through Caddy",
          out.status == 200 and cookie.startswith("__Host-saathi_session=") and "Secure" in cookie and
          "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/" in cookie and "Domain" not in cookie, cookie)
    check("the signed-out session no longer works", request("GET", "/api/auth/me", cookie=second, origin=False).status == 401)


def forwarded_addresses() -> None:
    """RATE_LIMIT_OTP_IP is 3/hour here. Changing X-Forwarded-For each time must not reset it: the backend sees
    the address Caddy saw, because Caddy ignores clients' forwarding headers and Uvicorn trusts only Caddy."""
    statuses = []
    for n in range(4):
        answer = request("POST", "/api/auth/request-code", body={"email": f"limit-{n}@example.test"},
                         headers={"X-Forwarded-For": f"203.0.113.{n + 1}", "X-Real-IP": f"198.51.100.{n + 1}",
                                  "Forwarded": f"for=192.0.2.{n + 1}"})
        statuses.append(answer.status)
    check("a forged X-Forwarded-For doesn't escape the per-address limit", statuses[:3] == [503] * 3 and
          statuses[3] == 429, str(statuses))


def chat_and_chess(token: str) -> None:
    turn = {"persona": "aarav", "message": "Hello from the deployment check.", "turn_id": uuid.uuid4().hex,
            "remember": True, "voice_replies": False}
    reply = request("POST", "/api/chat", body=turn, cookie=token, timeout=120)
    check("a chat turn completes through Caddy with the scripted model", reply.status == 200 and
          "scripted reply" in reply.json().get("reply", ""), f"{reply.status} {reply.body[:200]}")
    again = request("POST", "/api/chat", body=turn, cookie=token, timeout=120)
    check("retrying the same turn replays it", again.status == 200 and again.json().get("replayed") is True,
          f"{again.status} {again.body[:120]}")
    created = request("POST", "/api/games/matches", cookie=token, body={
        "game": "chess", "companion": "aarav", "difficulty": "easy", "first": "companion", "request_id": uuid.uuid4().hex})
    match = created.json() if created.status == 201 else {}
    moved = request("POST", f"/api/games/matches/{match.get('id')}/companion-move", cookie=token,
                    body={"version": match.get("version", 1)}, timeout=60)
    moves = moved.json().get("moves", []) if moved.status == 200 else []
    check("Chess: the real engine moves for the companion in the container",
          created.status == 201 and moved.status == 200 and len(moves) == 1, f"{created.status} {moved.status}")


ADULT = {"preferred_name": "Smoke", "age": 30, "preferred_language": "english"}
CHAT_LIMIT, GLOBAL_CHAT_LIMIT = 40, 60          # USAGE_DAILY_CHAT_TURNS and its global, deploy/test.env


def adult(user_id: str) -> str:
    token = sign_in(user_id)
    saved = request("PUT", "/api/profile", body=ADULT, cookie=token)
    assert saved.status == 200, f"profile for {user_id}: {saved.status}"
    return token


def turn(token: str, message: str = "Hello from the smoke test.", persona: str = "aarav", timeout: float = 120):
    body = {"persona": persona, "message": message, "turn_id": uuid.uuid4().hex, "remember": False,
            "voice_replies": False}
    return request("POST", "/api/chat", body=body, cookie=token, timeout=timeout)


def at_once(calls) -> list[Response]:
    """Run the calls together, each on its own thread and connection; their answers in order."""
    import threading
    answers = [None] * len(calls)

    def one(n):
        answers[n] = calls[n]()
    workers = [threading.Thread(target=one, args=(n,)) for n in range(len(calls))]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=180)
    return answers


def chat_turns_used(user_id: str) -> int:
    used = psql("SELECT coalesce(sum(quantity), 0) FROM provider_usage_daily WHERE metric = 'chat_turns' "
                f"AND user_id = '{user_id}' AND usage_date = (now() AT TIME ZONE 'utc')::date")
    return int(used or 0)


def set_chat_turns(user_id: str, quantity: int) -> None:
    psql("INSERT INTO provider_usage_daily (user_id, usage_date, provider, metric, quantity, updated_at) "
         f"VALUES ('{user_id}', (now() AT TIME ZONE 'utc')::date, 'groq', 'chat_turns', {quantity}, now()) "
         "ON CONFLICT (user_id, usage_date, provider, metric) DO UPDATE SET quantity = EXCLUDED.quantity")


def beta_access() -> None:
    token = sign_in("smoke-young")
    young = request("PUT", "/api/profile", body={**ADULT, "age": 17}, cookie=token)
    check("a profile under the minimum age (18) is refused", young.status == 422 and
          young.json().get("code") == "age_below_minimum", f"{young.status} {young.body[:120]}")
    unprofiled = turn(token, persona="friend")
    check("no companion answers an account without a saved age", unprofiled.status == 403 and
          unprofiled.json().get("code") == "age_below_minimum", str(unprofiled.status))


def budgets_under_concurrency() -> None:
    """Reservations are atomic in PostgreSQL: requests arriving together never pass a limit. Each account's
    count is set close to its limit first (the counters are quantities only), so a few requests reach it."""
    personas = [character["key"] for category in request("GET", "/api/personas", origin=False).json()
                for character in category["characters"]]
    token = adult("smoke-budget")
    set_chat_turns("smoke-budget", CHAT_LIMIT - 3)
    answers = at_once([lambda persona=persona: turn(token, persona=persona) for persona in personas])
    statuses = sorted(answer.status for answer in answers)
    check(f"{len(personas)} turns at once from one account stop exactly at its daily limit",
          statuses.count(200) == 3 and statuses.count(429) == len(personas) - 3 and
          chat_turns_used("smoke-budget") == CHAT_LIMIT, f"{statuses} used {chat_turns_used('smoke-budget')}")
    before = chat_turns_used("*")
    tokens = [adult(f"smoke-global-{n}") for n in range(5)]
    set_chat_turns("*", GLOBAL_CHAT_LIMIT - 2)
    try:
        answers = at_once([lambda token=token: turn(token) for token in tokens])
        statuses = sorted(answer.status for answer in answers)
        check("turns at once from five accounts stop exactly at the global limit",
              statuses.count(200) == 2 and statuses.count(429) == 3 and chat_turns_used("*") == GLOBAL_CHAT_LIMIT,
              f"{statuses} used {chat_turns_used('*')}")
    finally:
        set_chat_turns("*", before + 2)          # back to what was really used, so later checks have room


def busy_and_paused() -> None:
    """PROVIDER_MAX_CONCURRENCY is 4 and PROVIDER_QUEUE_SECONDS 5 here; a held turn takes eight seconds."""
    holders = [adult(f"smoke-held-{n}") for n in range(4)]
    waiting = adult("smoke-waiting")
    import threading
    held = []
    workers = [threading.Thread(target=lambda token=token: held.append(
        turn(token, "[held turn for the busy check] still there?").status)) for token in holders]
    for worker in workers:
        worker.start()
    time.sleep(1.5)
    started = time.monotonic()
    busy = turn(waiting)
    waited = time.monotonic() - started
    for worker in workers:
        worker.join(timeout=60)
    check("with every provider place taken, the next turn waits, then answers busy with Retry-After",
          busy.status == 503 and busy.json().get("code") == "busy" and busy.header("retry-after") == "10" and
          4 <= waited < 8, f"{busy.status} {busy.body[:100]} after {waited:.1f}s")
    check("the held turns all complete", sorted(held) == [200] * 4, str(held))
    check("the busy turn's budget was given back", chat_turns_used("smoke-waiting") == 0,
          str(chat_turns_used("smoke-waiting")))
    check("once a place frees up, turns are answered again", turn(waiting).status == 200)
    paused = turn(waiting, "[spend limit for the pause check] hello")
    logs = compose("logs", "--no-log-prefix", "--since", "2m", "backend").stdout
    check("Groq's spend limit pauses replies with plain words (503 ai_paused)", paused.status == 503 and
          paused.json().get("code") == "ai_paused" and "Groq" not in paused.json().get("detail", ""),
          f"{paused.status} {paused.body[:160]}")
    check("and alerts the operator with a CRITICAL log line", '"level": "CRITICAL"' in logs and
          "provider_spend_blocked" in logs)


def restart_and_persistence(token: str) -> None:
    compose("restart", "backend", timeout=120)
    check("the backend is ready again after a restart", wait_until(lambda: healthy("backend"), 90))
    me = request("GET", "/api/auth/me", cookie=token, origin=False)
    check("sessions and data survive a backend restart", me.status == 200, str(me.status))
    check("the ledger is still verified after the restart",
          request("GET", "/api/health/ready", origin=False).status == 200)
    compose("up", "-d", "--force-recreate", "--wait", "backend", timeout=180)
    check("a recreated backend container is ready, with the same ledger volume",
          request("GET", "/api/health/ready", origin=False).status == 200)
    check("sessions and data survive container recreation",
          request("GET", "/api/auth/me", cookie=token, origin=False).status == 200)


def graceful_shutdown(token: str) -> None:
    """SIGTERM lets a turn in flight finish (the scripted model holds this one for three seconds), then exits.
    Uvicorn re-raises the signal after its graceful shutdown, so the exit status is 143 (or 0)."""
    import threading
    outcome = {}

    def slow_turn():
        turn = {"persona": "aarav", "message": "[slow turn for the shutdown check] still there?",
                "turn_id": uuid.uuid4().hex, "remember": True, "voice_replies": False}
        outcome["response"] = request("POST", "/api/chat", body=turn, cookie=token, timeout=60)

    worker = threading.Thread(target=slow_turn)
    worker.start()
    time.sleep(1.0)
    started = time.monotonic()
    compose("stop", "-t", "40", "backend", timeout=120)
    took = time.monotonic() - started
    worker.join(timeout=60)
    answer = outcome.get("response")
    container = compose("ps", "-a", "-q", "backend").stdout.strip()
    code = run("docker", "inspect", "--format", "{{.State.ExitCode}}", container).stdout.strip()
    logs = compose("logs", "--no-log-prefix", "--tail", "40", "backend").stdout
    check("a turn in flight when SIGTERM arrives still completes", answer is not None and answer.status == 200 and
          "scripted reply" in answer.body.decode(), f"{getattr(answer, 'status', None)}")
    check("the backend then stops cleanly, within the grace period", code in ("0", "143") and 1.0 < took < 35 and
          "Application shutdown complete" in logs, f"exit {code} in {took:.1f}s")
    compose("start", "backend", timeout=120)
    check("and starts again", wait_until(lambda: healthy("backend"), 90))


def ledger_refusals() -> None:
    missing_volume = one_off_backend()
    check("without the ledger volume the backend refuses to start", missing_volume.returncode != 0 and
          "volume_not_mounted" in (missing_volume.stdout + missing_volume.stderr),
          (missing_volume.stdout + missing_volume.stderr)[-300:])
    run("docker", "volume", "create", "saathi-prodtest-ledger-empty")
    try:
        empty = one_off_backend(volume="saathi-prodtest-ledger-empty")
        check("with an empty replacement volume it refuses to start", empty.returncode != 0 and
              "deletion_ledger_refused" in (empty.stdout + empty.stderr), (empty.stdout + empty.stderr)[-300:])
    finally:
        run("docker", "volume", "rm", "saathi-prodtest-ledger-empty", check_exit=False)
    run("docker", "volume", "create", "saathi-prodtest-ledger-damaged")
    try:
        # A copy of the real ledger, owned and protected as the backend expects, with one line changed in place.
        run("docker", "run", "--rm", "--user", "0", "-v", f"{LEDGER_VOLUME}:/from:ro",
            "-v", "saathi-prodtest-ledger-damaged:/to", "--entrypoint", "sh", "saathi-prodtest-backend", "-c",
            "cp -a /from/. /to/ && chown 10001:10001 /to && chmod 700 /to && python -c \""
            "p = '/to/deletions.log'; data = open(p, 'rb').read(); "
            "open(p, 'r+b').write(data.replace(b'saathi-prodtest', b'saathi-PRODTEST'))\"")
        damaged = one_off_backend(volume="saathi-prodtest-ledger-damaged")
        output = damaged.stdout + damaged.stderr
        check("with a changed ledger it refuses to start", damaged.returncode != 0 and "deletion_ledger_refused" in output,
              output[-300:])
    finally:
        run("docker", "volume", "rm", "saathi-prodtest-ledger-damaged", check_exit=False)
    production = one_off_backend("-e", "SAATHI_ENVIRONMENT=production", volume=LEDGER_VOLUME)
    output = production.stdout + production.stderr
    check("the production profile refuses the test stack's unsafe settings", production.returncode != 0 and
          all(code in output for code in ("database_tls_not_verified", "cors_origin_local", "groq_endpoint_changed")),
          output[-400:])
    switched = one_off_backend("-e", "SAATHI_ENVIRONMENT=development", "-e", "ACCOUNT_DELETION_LEDGER_PATH=",
                               "-e", "ACCOUNT_DELETION_LEDGER_REQUIRE_MOUNT=false")
    output = switched.stdout + switched.stderr
    check("switching to development and clearing the ledger settings doesn't bypass the binding",
          switched.returncode != 0 and "deletion_ledger_refused" in output, output[-300:])


def runtime_damage(token: str) -> None:
    compose("exec", "-T", "backend", "chmod", "644", LEDGER_FILE)
    try:
        stopped = wait_until(lambda: request("GET", "/api/health/ready", origin=False).status == 503, 30)
        check("readiness fails within seconds when the ledger's permissions change at runtime", stopped)
        private = request("GET", "/api/auth/me", cookie=token, origin=False)
        check("and private requests stop (503), not only readiness", private.status == 503, str(private.status))
        check("liveness still answers, so the operator can see why",
              request("GET", "/api/health/live", origin=False).status == 200)
        failing = request("GET", "/api/health/ready", origin=False)
        check("readiness names the check only", failing.status == 503 and failing.json() ==
              {"status": "not_ready", "failing": ["ledger"]}, failing.body[:200])
    finally:
        compose("exec", "-T", "backend", "chmod", "600", LEDGER_FILE, check_exit=False)
    compose("restart", "backend", timeout=120)
    check("after the operator fixes it and restarts, the backend serves again", wait_until(lambda: healthy("backend"), 90)
          and request("GET", "/api/auth/me", cookie=token, origin=False).status == 200)


def read_only_and_isolation() -> None:
    written = compose("exec", "-T", "backend", "sh", "-c", "touch /app/x 2>&1; echo $?", check_exit=False).stdout
    check("the backend's root filesystem is read-only", written.strip().endswith("1"), written[-120:])
    probe = compose("exec", "-T", "backend", "python", "-c",
                    "import socket; socket.setdefaulttimeout(3)\n"
                    "try:\n socket.create_connection(('1.1.1.1', 443)); print('reachable')\n"
                    "except OSError: print('unreachable')", check_exit=False).stdout.strip()
    check("the test backend has no route to the internet", probe == "unreachable", probe)
    published = run("docker", "ps", "--filter", "label=com.docker.compose.project=saathi-prodtest",
                    "--format", "{{.Names}} {{.Ports}}").stdout
    exposed = [line for line in published.splitlines() if "->" in line]
    check("only Caddy publishes a port, on loopback", len(exposed) == 1 and "web" in exposed[0] and
          "127.0.0.1:8443->8443" in exposed[0], published)


def stats(label: str) -> None:
    found = run("docker", "stats", "--no-stream", "--format", "{{.Name}} cpu={{.CPUPerc}} mem={{.MemUsage}}").stdout
    print(f"\nResources ({label}):")
    for line in found.splitlines():
        if line.startswith("saathi-prodtest"):
            print("  " + line)


def measure(token: str) -> None:
    """Measured, not assumed: idle after a quiet spell, then during a burst of chat turns and Chess moves."""
    import threading
    time.sleep(20)
    stats("idle, 20 s after the last request")
    done = []

    def burst(n: int):
        for i in range(4):          # 20 turns in all: under the account's 30 a minute; one conversation each
            turn = {"persona": "aarav", "message": f"Load check {n}-{i}", "turn_id": uuid.uuid4().hex,
                    "conversation_id": f"load-{n}", "remember": True, "voice_replies": False}
            done.append(request("POST", "/api/chat", body=turn, cookie=token, timeout=120).status)
    workers = [threading.Thread(target=burst, args=(n,)) for n in range(5)]
    started = time.monotonic()
    for worker in workers:
        worker.start()
    time.sleep(1.5)
    stats("during 5 concurrent clients sending chat turns")
    for worker in workers:
        worker.join(timeout=180)
    took = time.monotonic() - started
    print(f"  {len(done)} chat turns from 5 clients in {took:.1f}s; statuses {sorted(set(done))}")
    check("concurrent chat turns from five clients all complete", done.count(200) == 20, str(sorted(set(done))))
    for image in ("saathi-prodtest-backend", "saathi-prodtest-web"):
        size = int(run("docker", "image", "inspect", "--format", "{{.Size}}", image).stdout)
        print(f"  {image}: {size / 1e6:.0f} MB")


def main() -> int:
    global context
    with tempfile.TemporaryDirectory() as folder:
        authority = Path(folder) / "root.crt"
        compose("cp", "web:/data/caddy/pki/authorities/local/root.crt", str(authority))
        context = ssl.create_default_context(cafile=str(authority))
        token = sign_in("smoke-user-1")
        for section in (images, routing, headers, lambda: sessions_and_origin(token), forwarded_addresses,
                        lambda: chat_and_chess(token), beta_access, budgets_under_concurrency, busy_and_paused,
                        read_only_and_isolation, lambda: measure(token),
                        lambda: restart_and_persistence(token), lambda: graceful_shutdown(token), ledger_refusals,
                        lambda: runtime_damage(token)):
            try:
                section()
            except Exception as error:          # a broken step is a failure, and the next one still runs
                check(f"{getattr(section, '__name__', 'step')} ran", False, f"{type(error).__name__}: {error}"[:400])
    print(f"\n{len(failures)} failed" if failures else "\nAll container checks passed.")
    return len(failures)


if __name__ == "__main__":
    sys.exit(main())
