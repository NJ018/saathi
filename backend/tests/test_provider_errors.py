import httpx
import pytest
from elevenlabs.core.api_error import ApiError as ElevenLabsAPIError
from groq import APIConnectionError, APIStatusError
from sqlalchemy import text
from unittest.mock import AsyncMock

from app.api import chat
from app.db import session


@pytest.mark.parametrize("upstream_status, expected_status, expected_message", [
    (401, 502, "authentication failed"),
    (403, 502, "authentication failed"),
    (404, 502, "model or voice is unavailable"),
    (429, 503, "usage limit reached"),
    (500, 502, "could not complete"),
])
def test_groq_failures_are_readable_and_include_cors(
    local_client, fake_models, upstream_status, expected_status, expected_message
):
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    fake_models["chat"].invoke.side_effect = APIStatusError(
        "private-provider-body", response=httpx.Response(upstream_status, request=request),
        body={"secret": "private-provider-body"},
    )
    with local_client() as client:
        response = client.post(
            "/chat", headers={"Origin": "http://localhost:5173"},
            json={"user_id": "error-test", "persona": "friend", "message": "Hello"},
        )
    assert response.status_code == expected_status
    assert expected_message in response.json()["detail"]
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "private-provider-body" not in response.text


def test_groq_connection_failure_is_readable(local_client, fake_models):
    fake_models["chat"].invoke.side_effect = APIConnectionError(
        request=httpx.Request("POST", "https://api.groq.com")
    )
    with local_client() as client:
        response = client.post("/chat", json={
            "user_id": "error-test", "persona": "friend", "message": "Hello"
        })
    assert response.status_code == 502
    assert "Groq could not complete" in response.json()["detail"]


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
            json={"user_id": "error-test", "persona": "friend", "message": "Hello"},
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
            "user_id": "empty-audio-test", "persona": "friend", "message": "Hello"
        })
    assert response.status_code == 200
    assert response.json()["reply"]
    assert response.json()["audio_b64"] is None
