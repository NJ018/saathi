import httpx
import pytest
from elevenlabs.core.api_error import ApiError as ElevenLabsAPIError
from groq import APIConnectionError, APIStatusError
from sqlalchemy import text
from unittest.mock import AsyncMock

from app.api import chat
from app.db import session


@pytest.mark.parametrize("upstream_status, expected_status, expected_code, expected_message", [
    (401, 502, "provider_auth_failed", "Companion replies aren’t available right now"),
    (403, 502, "provider_auth_failed", "Companion replies aren’t available right now"),
    (404, 502, "provider_unavailable", "Companion replies aren’t available right now"),
    (429, 503, "provider_quota", "getting a lot of messages"),
    (500, 502, "provider_error", "couldn’t reply just now"),
])
def test_groq_failures_are_readable_and_include_cors(
    local_client, fake_models, upstream_status, expected_status, expected_code, expected_message
):
    """People get plain words; what the operator must fix (a key, a model setting) is only in the log."""
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    fake_models["chat"].invoke.side_effect = APIStatusError(
        "private-provider-body", response=httpx.Response(upstream_status, request=request),
        body={"secret": "private-provider-body"},
    )
    with local_client() as client:
        response = client.post(
            "/chat", headers={"Origin": "http://localhost:5173"},
            json={"persona": "friend", "message": "Hello"},
        )
    assert response.status_code == expected_status
    assert response.json()["code"] == expected_code
    assert expected_message in response.json()["detail"]
    assert not any(word in response.json()["detail"] for word in ("Groq", "API key", "quota", "settings"))
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "private-provider-body" not in response.text


def test_groq_connection_failure_is_readable(local_client, fake_models):
    fake_models["chat"].invoke.side_effect = APIConnectionError(
        request=httpx.Request("POST", "https://api.groq.com")
    )
    with local_client() as client:
        response = client.post("/chat", json={
            "persona": "friend", "message": "Hello"
        })
    assert response.status_code == 502
    assert response.json()["code"] == "provider_error"
    assert "couldn’t reply just now" in response.json()["detail"]


@pytest.mark.parametrize("error", [
    ElevenLabsAPIError(status_code=status, body={"secret": "private-provider-body"})
    for status in (401, 402, 404, 429, 500)
] + [httpx.ConnectError("private-provider-body"), httpx.ReadTimeout("private-provider-body")])
def test_voice_failure_returns_text_and_logs_usage(local_client, fake_models, monkeypatch, error):
    monkeypatch.setattr("app.graph.nodes.voice_decision.random.random", lambda: 0.0)
    monkeypatch.setattr(chat, "synthesize", AsyncMock(side_effect=error))
    with local_client() as client:
        response = client.post(
            "/chat", headers={"Origin": "http://localhost:5173"},
            json={"persona": "friend", "message": "Hello"},
        )

        async def event_count():
            async with session.engine.connect() as connection:
                return (await connection.execute(text("SELECT COUNT(*) FROM usage_events"))).scalar_one()

        assert client.portal.call(event_count) == 1
    assert response.status_code == 200
    assert response.json()["reply"] == "That sounds really hard. What has been weighing on you most?"
    assert response.json()["audio_b64"] is None
    assert response.json()["ai_notice"]
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "private-provider-body" not in response.text


def test_empty_audio_returns_text(local_client, fake_models, monkeypatch):
    monkeypatch.setattr("app.graph.nodes.voice_decision.random.random", lambda: 0.0)
    monkeypatch.setattr(chat, "synthesize", AsyncMock(return_value=b""))
    with local_client() as client:
        response = client.post("/chat", json={
            "persona": "friend", "message": "Hello"
        })
    assert response.status_code == 200
    assert response.json()["reply"]
    assert response.json()["audio_b64"] is None


def spend_block():
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    body = {"error": {"message": "private-provider-body", "type": "invalid_request_error", "code": "blocked_api_access"}}
    return APIStatusError("private-provider-body", response=httpx.Response(400, request=request), body=body)


def spend_alerts(caplog) -> int:
    return sum(record.getMessage() == "provider_spend_blocked" and record.levelname == "CRITICAL"
               for record in caplog.records)


def test_groqs_spend_limit_pauses_replies_and_alerts_the_operator_once_a_minute(local_client, fake_models, caplog):
    from app import llm
    llm.reset_spend_alert()
    fake_models["chat"].invoke.side_effect = spend_block()
    caplog.set_level("INFO")
    with local_client() as client:
        answers = [client.post("/chat", json={"persona": "friend", "message": "Hello"}) for _ in range(3)]
    for answer in answers:
        assert answer.status_code == 503 and answer.json()["code"] == "ai_paused"
        assert "paused for now" in answer.json()["detail"] and "private-provider-body" not in answer.text
    assert spend_alerts(caplog) == 1, "one alert, not one per message"
    llm.reset_spend_alert()


def test_a_spend_block_caught_inside_a_feature_still_alerts(caplog):
    """Stories, game lines and the safety model catch provider errors themselves; the alert still goes out."""
    from app import llm
    from app.graph.nodes.safety import guard_verdict
    llm.reset_spend_alert()
    caplog.set_level("INFO")
    model = AsyncMock()
    model.invoke = lambda *args: (_ for _ in ()).throw(spend_block())
    assert guard_verdict([], "Hello", model=model) == (True, {}), "an unreachable safety model still fails safe"
    assert spend_alerts(caplog) == 1
    assert llm.spend_blocked(APIConnectionError(request=httpx.Request("POST", "https://api.groq.com"))) is False
    llm.reset_spend_alert()
