import sys
from pathlib import Path
from unittest.mock import Mock

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def turn_message(reply="That sounds really hard. What has been weighing on you most?", **updates):
    from langchain_core.messages import AIMessage
    from app.graph.nodes.understand import CompanionTurn
    values = dict(reply=reply, crisis=False, emotion="anxiety", intensity=.7,
                  confidence=.8, intent="comfort", language="english", topic="exams", strategy="reflection")
    values.update(updates)
    return AIMessage(CompanionTurn(**values).model_dump_json())


@pytest.fixture
def fake_models(monkeypatch):
    from app.graph.nodes import respond
    model = Mock()
    model.bind.return_value = model
    model.invoke.return_value = turn_message()
    monkeypatch.setattr(respond, "chat_model", lambda: model)
    monkeypatch.setattr("app.graph.nodes.voice_decision.random.random", lambda: 1.0)
    return {"chat": model}


@pytest.fixture
def local_client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app import main
    from app.api import chat, memories
    from app.db import session

    database_url = f"sqlite+aiosqlite:///{tmp_path / 'app.db'}"
    engine = create_async_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(main.settings, "database_url", database_url)
    monkeypatch.setattr(main.settings, "checkpoint_path", str(tmp_path / "checkpoints.db"))
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(session, "engine", engine)
    monkeypatch.setattr(chat, "SessionLocal", sessions)
    monkeypatch.setattr(memories, "SessionLocal", sessions)
    monkeypatch.setattr(chat, "_last_notice", {})

    # Each context runs the real lifespan with fresh graph/checkpointer resources.
    return lambda: TestClient(main.app)
