from fastapi.testclient import TestClient

from app.main import app
from app.personas.registry import get_persona


def test_partner_is_adults_only_and_friend_is_not():
    assert get_persona("partner").adults_only is True
    assert get_persona("friend").adults_only is False


def test_personas_returns_five_personas():
    # No context manager: these routes do not need database/graph startup.
    client = TestClient(app)

    response = client.get("/personas")

    assert response.status_code == 200
    personas = response.json()
    assert len(personas) == 5
    assert {persona["key"] for persona in personas} == {
        "friend", "sibling", "parent", "counsellor", "partner"
    }
    assert sum(len(persona["characters"]) for persona in personas) == 9
    assert next(persona for persona in personas if persona["key"] == "counsellor")["characters"][0]["name"] == "Kabir"


def test_chat_rejects_partner_for_non_adult(local_client):
    with local_client() as client:
        response = client.post("/chat", json={
            "persona": "partner", "message": "Hello", "is_adult": False,
        })

    assert response.status_code == 403
    assert "18 and older" in response.json()["detail"]


def test_unknown_persona_returns_404(local_client):
    with local_client() as client:
        response = client.post("/chat", json={"persona": "unknown", "message": "Hello"})

    assert response.status_code == 404
    assert response.json()["detail"] == "unknown persona"
    assert response.json()["code"] == "not_found"
