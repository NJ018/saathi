import httpx
import pytest
from elevenlabs.core.api_error import ApiError as ElevenLabsAPIError
from groq import APIConnectionError, APIStatusError
from unittest.mock import AsyncMock

from app.api import chat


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
    fake_models["safety"].invoke.side_effect = APIStatusError(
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
    fake_models["safety"].invoke.side_effect = APIConnectionError(
        request=httpx.Request("POST", "https://api.groq.com")
    )
    with local_client() as client:
        response = client.post("/chat", json={
            "user_id": "error-test", "persona": "friend", "message": "Hello"
        })
    assert response.status_code == 502
    assert "Groq could not complete" in response.json()["detail"]


def test_voice_provider_failure_is_readable(local_client, fake_models, monkeypatch):
    monkeypatch.setattr("app.graph.nodes.voice_decision.random.random", lambda: 0.0)
    monkeypatch.setattr(chat, "synthesize", AsyncMock(side_effect=ElevenLabsAPIError(
        status_code=401, body={"secret": "private-provider-body"}
    )))
    with local_client() as client:
        response = client.post(
            "/chat", headers={"Origin": "http://localhost:5173"},
            json={"user_id": "error-test", "persona": "friend", "message": "Hello"},
        )
    assert response.status_code == 502
    assert "ElevenLabs authentication failed" in response.json()["detail"]
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "private-provider-body" not in response.text
