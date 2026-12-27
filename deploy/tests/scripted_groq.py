"""A scripted stand-in for Groq's chat API, for the isolated container test stack only (deploy/compose.test.yaml).

It runs in its own container on the stack's internal network, so the backend image under test is exactly the
production image: no test code is added to it. Standard library only. It never logs or keeps what it is sent.

* A request for a JSON object (a companion's turn) gets a fixed, valid turn.
* Any other request (the safety classifier) gets "OK".
* A request whose messages contain SLOW_MARKER waits three seconds first, so the smoke test can stop the
  backend while a turn is in flight and see it finish (graceful shutdown).
* HELD_MARKER waits eight seconds, longer than the test stack's PROVIDER_QUEUE_SECONDS, so the smoke test can
  fill every provider place and see the next request refused as busy.
* SPEND_MARKER answers as Groq does once the organisation's spend limit is reached (400 blocked_api_access).
"""
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPLY = "This is a scripted reply from the deployment test stack."
SLOW_MARKER = "[slow turn for the shutdown check]"
HELD_MARKER = "[held turn for the busy check]"
SPEND_MARKER = "[spend limit for the pause check]"
TURN = {"reply": REPLY, "crisis": False, "emotion": "neutral", "intensity": 0.2, "confidence": 0.9,
        "intent": "casual", "language": "english", "topic": "deployment check", "strategy": "other", "memories": []}


class Handler(BaseHTTPRequestHandler):
    server_version = "scripted-groq"
    sys_version = ""

    def log_message(self, *args):          # nothing about requests is written anywhere
        pass

    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(200 if self.path == "/health" else 404, {"ok": self.path == "/health"})

    def do_POST(self):
        if not self.path.endswith("/chat/completions"):
            self._send(404, {"error": {"message": "not scripted", "type": "invalid_request_error"}})
            return
        length = int(self.headers.get("Content-Length") or 0)
        request = json.loads(self.rfile.read(length) or b"{}")
        said = " ".join(str(message.get("content", "")) for message in request.get("messages", []))
        if SPEND_MARKER in said:
            self._send(400, {"error": {"message": "Organization spend limit reached.", "type": "invalid_request_error",
                                       "code": "blocked_api_access"}})
            return
        if HELD_MARKER in said:
            time.sleep(8)
        elif SLOW_MARKER in said:
            time.sleep(3)
        wants_json = (request.get("response_format") or {}).get("type") == "json_object"
        content = json.dumps(TURN) if wants_json else "OK"
        self._send(200, {
            "id": f"chatcmpl-scripted-{time.monotonic_ns()}", "object": "chat.completion", "created": int(time.time()),
            "model": request.get("model", "scripted"),
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        })


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
