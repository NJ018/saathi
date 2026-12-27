"""A load test of the production images on the isolated test stack (docs/DEPLOYMENT.md#load-testing).

    bash deploy/tests/run.sh --keep        # build and start the stack, and leave it running
    python3 deploy/tests/load.py           # then this, from the repository root

It measures JoySide AI's own overhead: Caddy, FastAPI, LangGraph, PostgreSQL and the budget and turn bookkeeping.
Groq is the scripted stand-in, which answers at once, so these numbers say nothing about Groq's latency or rate
limits, and real turns take seconds longer. Nothing leaves the machine; every account is synthetic.

To measure capacity rather than budgets, the backend is recreated with deploy/tests/compose.load.yaml (budgets far
above what it sends, and the production provider cap of 8), and put back as it was afterwards. Each client keeps
one connection open, as a browser does. Standard library only.
"""
import http.client
import json
import statistics
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import smoke  # noqa: E402  (the stack's helpers: request, sign_in, psql, compose)

LOAD = ["-f", str(smoke.DEPLOY / "tests" / "compose.load.yaml")]
_connections = threading.local()


def keep_alive(method: str, path: str, *, body=None, cookie: str | None = None, timeout: float = 120) -> "smoke.Response":
    """smoke.request on one connection per thread, reconnecting when the server closes it."""
    headers = {"Origin": smoke.ORIGIN}
    if cookie:
        headers["Cookie"] = f"__Host-saathi_session={cookie}"
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    for attempt in (1, 2):
        connection = getattr(_connections, "connection", None)
        if connection is None:
            connection = _connections.connection = http.client.HTTPSConnection(
                smoke.HOST, smoke.PORT, context=smoke.context, timeout=timeout)
        try:
            connection.request(method, path, body=data, headers=headers)
            answer = connection.getresponse()
            return smoke.Response(answer.status, answer.getheaders(), answer.read())
        except (http.client.HTTPException, OSError):
            connection.close()
            _connections.connection = None
            if attempt == 2:
                raise


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))] if ordered else float("nan")


def sample_resources(stop: threading.Event, samples: list[dict]) -> None:
    while not stop.is_set():
        found = smoke.run("docker", "stats", "--no-stream", "--format", "{{json .}}", check_exit=False).stdout
        connections = smoke.psql("SELECT count(*) FROM pg_stat_activity WHERE datname = 'saathi'")
        for line in found.splitlines():
            row = json.loads(line)
            if row["Name"].startswith("saathi-prodtest"):
                samples.append({"name": row["Name"], "cpu": float(row["CPUPerc"].rstrip("%") or 0),
                                "memory": row["MemUsage"].split(" / ")[0], "connections": int(connections or 0)})
        stop.wait(2)


def scenario(name: str, clients: int, seconds: float, call, pause: float = 0.0) -> dict:
    latencies, statuses, lock = [], {}, threading.Lock()
    deadline = time.monotonic() + seconds

    def client(n: int):
        while time.monotonic() < deadline:
            started = time.monotonic()
            try:
                status = call(n).status
            except Exception as error:          # a timeout or a dropped connection is a result too
                status = type(error).__name__
            took = time.monotonic() - started
            with lock:
                latencies.append(took * 1000)
                statuses[status] = statuses.get(status, 0) + 1
            if pause:
                time.sleep(max(0.0, pause - took))

    stop, samples = threading.Event(), []
    sampler = threading.Thread(target=sample_resources, args=(stop, samples))
    sampler.start()
    began = time.monotonic()
    workers = [threading.Thread(target=client, args=(n,)) for n in range(clients)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    elapsed = time.monotonic() - began
    stop.set()
    sampler.join()
    backend = [s for s in samples if "backend" in s["name"]]
    return {
        "scenario": name, "clients": clients, "requests": len(latencies), "per_second": round(len(latencies) / elapsed, 1),
        "p50_ms": round(statistics.median(latencies)), "p95_ms": round(percentile(latencies, .95)),
        "p99_ms": round(percentile(latencies, .99)), "statuses": statuses,
        "backend_cpu_peak": max((s["cpu"] for s in backend), default=None),
        "backend_memory_last": backend[-1]["memory"] if backend else None,
        "database_connections_peak": max((s["connections"] for s in samples), default=None),
    }


def main() -> int:
    import ssl
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        authority = Path(folder) / "root.crt"
        smoke.compose("cp", "web:/data/caddy/pki/authorities/local/root.crt", str(authority))
        smoke.context = ssl.create_default_context(cafile=str(authority))
        smoke.compose(*LOAD, "up", "-d", "--wait", "backend", timeout=240)
        run_id = uuid.uuid4().hex[:6]
        accounts = []
        for n in range(48):
            token = smoke.sign_in(f"load-{run_id}-{n}")
            smoke.request("PUT", "/api/profile", body={"preferred_name": "Load", "age": 30,
                                                       "preferred_language": "english"}, cookie=token)
            accounts.append(token)

        def chat(n: int):
            body = {"persona": "aarav", "message": "A load test turn.", "turn_id": uuid.uuid4().hex,
                    "conversation_id": f"load-{n}", "remember": True, "voice_replies": False}
            return keep_alive("POST", "/api/chat", body=body, cookie=accounts[n])

        results = []
        try:
            results.append(scenario("public: GET /api/personas", 32, 15, lambda n: keep_alive("GET", "/api/personas")))
            results.append(scenario("signed in: GET /api/auth/me", 16, 15,
                                    lambda n: keep_alive("GET", "/api/auth/me", cookie=accounts[n])))
            # Each account stays under its 30 turns a minute (one every 2.5 s); the stack's provider cap is 4 at once.
            results.append(scenario("chat turns: 16 accounts, one every 2.5 s each", 16, 40, chat, pause=2.5))
            results.append(scenario("chat turns: 48 accounts, one every 2.5 s each", 48, 40, chat, pause=2.5))
        finally:
            smoke.compose("up", "-d", "--wait", "backend", timeout=240)          # back to deploy/test.env
        for result in results:
            print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
