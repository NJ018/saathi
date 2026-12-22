"""Tests can't spend provider credits, send email or touch a real database, whatever backend/.env holds."""
import asyncio
import socket
import threading

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.db import session
from app.llm import chat_model
from app.voice import stt


def test_no_credentials_are_loaded():
    assert not any((settings.groq_api_key, settings.elevenlabs_api_key, settings.supabase_url,
                    settings.supabase_publishable_key, settings.metrics_token))


def test_the_default_database_cannot_be_opened():
    async def connect():
        started = set(threading.enumerate())
        try:
            async with session.engine.connect() as connection:
                await connection.execute(text("select 1"))
        except OperationalError:
            # When a database can't be opened, aiosqlite tells its worker thread to stop without waiting,
            # and the thread then reports back to this event loop. Let it finish while the loop is open, or
            # it dies later with "Event loop is closed" and the warning lands on another test.
            for thread in set(threading.enumerate()) - started:
                thread.join()
            raise

    with pytest.raises(OperationalError):
        asyncio.run(connect())


async def fetch():
    async with httpx.AsyncClient() as client:
        await client.get("https://saathi.example.com")


@pytest.mark.parametrize("reach", [
    lambda: socket.create_connection(("192.0.2.1", 443)),
    lambda: httpx.get("https://saathi.example.com"),
    lambda: asyncio.run(fetch()),
    lambda: chat_model().invoke("hello"),
    lambda: asyncio.run(stt.transcribe("note.webm", b"audio")),
], ids=["socket", "http", "async http", "chat model", "transcription"])
def test_the_network_is_out_of_reach(reach, no_network, monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "not-a-real-key")
    monkeypatch.setattr(settings, "provider_max_retries", 0)
    with pytest.raises(Exception):
        reach()
    assert no_network
    no_network.clear()   # otherwise the guard would fail this test too
