"""Deployment safeguards (app.deployment, app.api.health, app.core.middleware, app.graph.fenced_saver): the
staging and production profile's refusals, liveness and readiness, the API's security headers, the session
cookie, and checkpoint tables provisioned only by the migration step. Offline, temporary files only."""
import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app import deployment
from app.api import auth, health
from app.config import settings
from app.db import session
from app.graph.fenced_saver import CheckpointSchemaError, open_saver
from app.services import stockfish
from tests.test_auth import CODE, EMAIL, mail_provider  # noqa: F401

PRODUCTION_LIKE = {
    "database_url": "postgresql+psycopg://saathi@db.example.test/saathi?sslmode=verify-full&sslrootcert=/run/secrets/ca.crt",
    "auth_cookie_secure": True,
    "cors_origins": ["https://saathi.example.test"],
    "db_auto_migrate": False,
    "tts_enabled": False,
    "voice_lounge_enabled": False,
    "usage_limits_enabled": True,
    "usage_daily_chat_turns": 150, "usage_global_daily_chat_turns": 1_500,
    "usage_daily_chat_tokens": 400_000, "usage_global_daily_chat_tokens": 6_000_000,
    "usage_daily_voice_notes": 30, "usage_global_daily_voice_notes": 300,
    "relax_story_global_daily_limit": 60, "relax_story_global_daily_attempts": 120,
    "auth_signups": "invite",
    "minimum_age": 18,
}


@pytest.fixture
def production(monkeypatch):
    for variable in (*deployment.GROQ_ENDPOINT_VARIABLES, *deployment.TRACING_VARIABLES):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(settings, "saathi_environment", "production")
    for name, value in PRODUCTION_LIKE.items():
        monkeypatch.setattr(settings, name, value)
    return monkeypatch


# --- The profile --------------------------------------------------------------------------------------------

def test_development_changes_nothing(monkeypatch):
    monkeypatch.setattr(settings, "saathi_environment", "development")
    monkeypatch.setattr(settings, "database_url", "sqlite+aiosqlite:///./saathi.db")
    monkeypatch.setattr(settings, "auth_cookie_secure", False)
    assert deployment.problems() == []


def test_a_production_like_configuration_passes(production):
    assert deployment.problems() == []
    deployment.enforce()


@pytest.mark.parametrize("name,value,problem", [
    ("database_url", "sqlite+aiosqlite:///./saathi.db", "database_not_postgresql"),
    ("auth_cookie_secure", False, "auth_cookie_not_secure"),
    ("cors_origins", [], "cors_origins_empty"),
    ("cors_origins", ["http://saathi.example.test"], "cors_origin_not_https"),
    ("cors_origins", ["https://localhost:8443"], "cors_origin_local"),
    ("db_auto_migrate", True, "db_auto_migrate_on"),
    ("tts_enabled", True, "tts_enabled"),
    ("voice_lounge_enabled", True, "voice_lounge_enabled"),
])
def test_production_refuses_each_unsafe_setting(production, name, value, problem):
    production.setattr(settings, name, value)
    assert problem in deployment.problems()
    with pytest.raises(deployment.DeploymentConfigError, match=problem) as refused:
        deployment.enforce()
    assert "saathi.example.test" not in str(refused.value), "codes only, never values"


@pytest.mark.parametrize("environment", deployment.PROTECTED)
@pytest.mark.parametrize("budget", deployment.REQUIRED_BUDGETS)
def test_staging_and_production_refuse_an_unlimited_budget(production, environment, budget):
    """0 means no limit, so a budget left unset or cleared must stop the backend, not lift the cap."""
    production.setattr(settings, "saathi_environment", environment)
    production.setattr(settings, budget, 0)
    assert deployment.problems() == [f"budget_unlimited:{budget.upper()}"]


@pytest.mark.parametrize("environment", deployment.PROTECTED)
def test_staging_and_production_refuse_budgets_switched_off(production, environment):
    production.setattr(settings, "saathi_environment", environment)
    production.setattr(settings, "usage_limits_enabled", False)
    assert deployment.problems() == ["usage_limits_off"]


@pytest.mark.parametrize("environment", deployment.PROTECTED)
def test_staging_and_production_refuse_open_sign_ups_and_an_age_under_18(production, environment):
    production.setattr(settings, "saathi_environment", environment)
    production.setattr(settings, "auth_signups", "open")
    assert deployment.problems() == ["signups_open"]
    production.setattr(settings, "auth_signups", "invite")
    for age in (1, 13, 17):
        production.setattr(settings, "minimum_age", age)
        assert deployment.problems() == ["minimum_age_below_18"]
    production.setattr(settings, "minimum_age", 21)
    assert deployment.problems() == []


def test_the_production_image_sets_invite_only_sign_ups_and_age_18():
    """The image's defaults are the safe ones, so an operator who leaves them out still gets them."""
    from pathlib import Path
    dockerfile = (Path(__file__).resolve().parents[2] / "deploy" / "backend.Dockerfile").read_text()
    assert "AUTH_SIGNUPS=invite" in dockerfile and "MINIMUM_AGE=18" in dockerfile


@pytest.mark.parametrize("query", ["", "?sslmode=require", "?sslmode=prefer", "?sslmode=disable"])
def test_production_refuses_a_database_connection_without_a_verified_certificate(production, query):
    production.setattr(settings, "database_url", f"postgresql+psycopg://saathi@db.example.test/saathi{query}")
    assert deployment.problems() == ["database_tls_not_verified"]
    production.setattr(settings, "saathi_environment", "staging")        # the test stack's internal network
    assert deployment.problems() == []


@pytest.mark.parametrize("variable", deployment.GROQ_ENDPOINT_VARIABLES)
def test_production_refuses_a_changed_groq_endpoint(production, variable):
    production.setenv(variable, "http://scripted-groq:8080")
    assert deployment.problems() == ["groq_endpoint_changed"]
    production.setattr(settings, "saathi_environment", "staging")
    assert deployment.problems() == []


@pytest.mark.parametrize("variable", deployment.TRACING_VARIABLES)
def test_staging_and_production_refuse_tracing_that_would_send_messages_elsewhere(production, variable):
    production.setenv(variable, "true")
    assert deployment.problems() == ["tracing_enabled"]
    production.setattr(settings, "saathi_environment", "staging")
    assert deployment.problems() == ["tracing_enabled"]
    production.setenv(variable, "false")
    assert deployment.problems() == []


def test_staging_allows_a_local_https_origin_for_testing_but_production_doesnt(production):
    production.setattr(settings, "cors_origins", ["https://localhost:8443"])
    production.setattr(settings, "saathi_environment", "staging")
    assert deployment.problems() == []
    production.setattr(settings, "saathi_environment", "production")
    assert deployment.problems() == ["cors_origin_local"]


def test_a_production_profile_with_unsafe_settings_never_starts(local_client, monkeypatch):
    monkeypatch.setattr(settings, "saathi_environment", "production")            # SQLite, as the tests use
    with pytest.raises(deployment.DeploymentConfigError, match="database_not_postgresql"):
        with local_client():
            pass


# --- Health -------------------------------------------------------------------------------------------------

def test_liveness_is_lightweight_and_never_cached(local_client):
    with local_client(user_id=None) as client:
        for path in ("/health", "/health/live"):
            response = client.get(path)
            assert response.json() == {"ok": True} and response.headers["cache-control"] == "no-store"


def test_readiness_checks_the_database_schema_and_checkpoints_and_says_only_what_failed(local_client, monkeypatch):
    with local_client(user_id=None) as client:
        ready = client.get("/health/ready")
        assert ready.status_code == 200 and ready.json() == {"status": "ready"}
        assert ready.headers["cache-control"] == "no-store"

        async def old_schema():
            async with session.engine.begin() as connection:
                await connection.execute(text("UPDATE alembic_version SET version_num = '0011_account_deletions'"))
        client.portal.call(old_schema)
        health.reset()
        not_ready = client.get("/health/ready")
        assert not_ready.status_code == 503 and not_ready.json() == {"status": "not_ready", "failing": ["schema"]}

        class Unreachable:
            def connect(self):
                raise ConnectionError("database down")
        with monkeypatch.context() as patched:
            patched.setattr(health, "database", SimpleNamespace(engine=Unreachable()))
            health.reset()
            assert client.get("/health/ready").json()["failing"] == ["database"]
        client.app.state.saver, saver = None, client.app.state.saver
        health.reset()
        assert "checkpoints" in client.get("/health/ready").json()["failing"]
        client.app.state.saver = saver


def test_readiness_probes_share_one_result_and_write_nothing(local_client, monkeypatch):
    calls = []
    real = health._run

    async def counted(request):
        calls.append(1)
        return await real(request)
    monkeypatch.setattr(health, "_run", counted)
    with local_client(user_id=None) as client:
        before = client.portal.call(table_sizes)
        for _ in range(20):
            assert client.get("/health/ready").status_code == 200
        assert len(calls) == 1, "a flood of probes reuses one result"
        assert client.portal.call(table_sizes) == before


async def table_sizes():
    async with session.engine.connect() as connection:
        names = [row[0] for row in await connection.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'"))]
        return {name: (await connection.execute(text(f'SELECT count(*) FROM "{name}"'))).scalar() for name in names}


def test_readiness_requires_stockfish_only_where_the_profile_does(local_client, monkeypatch):
    monkeypatch.setattr(stockfish, "find_binary", lambda: None)
    with local_client(user_id=None) as client:
        assert client.get("/health/ready").status_code == 200, "development runs without it"
        monkeypatch.setattr(health, "protected_environment", lambda: True)
        monkeypatch.setattr(health.guard, "ensure_fresh", lambda timeout: _true())
        health.reset()
        assert client.get("/health/ready").json() == {"status": "not_ready", "failing": ["stockfish"]}


async def _true():
    return True


# --- Headers and cookies ------------------------------------------------------------------------------------

def test_api_responses_carry_safe_headers_and_private_ones_are_never_cached(local_client):
    with local_client() as client:
        for path in ("/health/live", "/auth/me", "/does-not-exist"):
            response = client.get(path)
            assert response.headers["x-content-type-options"] == "nosniff", path
            assert response.headers["x-frame-options"] == "DENY"
            assert response.headers["referrer-policy"] == "no-referrer"
            assert response.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
        assert client.get("/auth/me").headers["cache-control"] == "no-store"
        assert client.get("/account/deletion").headers["cache-control"] == "no-store"
        assert client.get("/does-not-exist").json()["code"] == "not_found", "an API error stays JSON"


def test_the_session_cookie_is_host_only_secure_httponly_and_lax(local_client, mail_provider):  # noqa: F811
    with local_client(user_id=None) as client:
        verified = client.post("/auth/verify-code", json={"email": EMAIL, "code": CODE})
        assert verified.status_code == 200
        cookie = verified.headers["set-cookie"]
        assert cookie.startswith("__Host-saathi_session=") and auth.cookie_name() == "__Host-saathi_session"
        assert all(flag in cookie for flag in ("Path=/", "Secure", "HttpOnly", "SameSite=lax"))
        assert "Domain=" not in cookie, "a __Host- cookie names no domain"


# --- Checkpoint schema --------------------------------------------------------------------------------------

def test_production_startup_never_creates_checkpoint_tables_and_the_migration_step_does(tmp_path):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'app.db'}"
    checkpoints = str(tmp_path / "checkpoints.db")

    async def scenario():
        with pytest.raises(CheckpointSchemaError, match="python -m app.db.migrate"):
            async with open_saver(database_url, checkpoints, setup=False):
                pass
        async with open_saver(database_url, checkpoints, setup=True):
            pass
        async with open_saver(database_url, checkpoints, setup=False) as saver:
            assert saver is not None
    asyncio.run(scenario())
