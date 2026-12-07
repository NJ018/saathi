import sys
from pathlib import Path
from unittest.mock import Mock

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def fake_models(monkeypatch):
    from langchain_core.messages import AIMessage

    from app.graph.nodes import checker, respond, safety, understand

    safety_model = Mock()
    safety_model.invoke.return_value = AIMessage("OK")
    checker_model = Mock()
    checker_model.invoke.return_value = AIMessage("PASS")
    understanding = understand.Understanding(
        emotion="worried", topic="exams", strategy="reflection"
    )
    understand_model = Mock()
    understand_model.with_structured_output.return_value.invoke.return_value = understanding
    chat_model = Mock()
    chat_model.invoke.return_value = AIMessage(
        "That sounds really hard. What has been weighing on you most?"
    )
    monkeypatch.setattr(safety, "judge_model", lambda: safety_model)
    monkeypatch.setattr(checker, "judge_model", lambda: checker_model)
    monkeypatch.setattr(understand, "judge_model", lambda: understand_model)
    monkeypatch.setattr(respond, "chat_model", lambda: chat_model)
    # Keep voice deterministic; individual voice tests explicitly enable it.
    monkeypatch.setattr("app.graph.nodes.voice_decision.random.random", lambda: 1.0)
    return {
        "safety": safety_model,
        "checker": checker_model,
        "understand": understand_model,
        "chat": chat_model,
    }


@pytest.fixture
def local_client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app import main
    from app.api import chat
    from app.db import session

    database_url = f"sqlite+aiosqlite:///{tmp_path / 'app.db'}"
    engine = create_async_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(main.settings, "database_url", database_url)
    monkeypatch.setattr(main.settings, "checkpoint_path", str(tmp_path / "checkpoints.db"))
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(session, "engine", engine)
    monkeypatch.setattr(chat, "SessionLocal", sessions)
    monkeypatch.setattr(chat, "_last_notice", {})

    # Each context runs the real lifespan with fresh graph/checkpointer resources.
    return lambda: TestClient(main.app)
