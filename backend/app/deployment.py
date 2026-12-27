"""The deployment profile (`SAATHI_ENVIRONMENT`) and the settings `staging` and `production` refuse
(docs/DEPLOYMENT.md#configuration).

`development` (the default outside the production image) changes nothing. `staging` and `production` refuse to
start, before touching the database, if any of these hold:

* the database isn't PostgreSQL;
* `AUTH_COOKIE_SECURE` is off;
* `CORS_ORIGINS` is empty or names a non-HTTPS origin (production also refuses localhost and loopback hosts);
* `DB_AUTO_MIGRATE` is on: production schemas change only through `python -m app.db.migrate`;
* spoken replies (`TTS_ENABLED`) or the Voice Lounge (`VOICE_LOUNGE_ENABLED`) are on: they stay off in V1;
* LangSmith or LangChain tracing is on: it would send users' messages to another service (and through orjson,
  whose open advisories are otherwise unreachable here: docs/DEPLOYMENT.md#dependency-audits);
* a daily budget is off or unlimited: `USAGE_LIMITS_ENABLED` is off, or a chat, token or voice note limit (per
  account or across all accounts) or the global written-story limits are 0, which means no limit. A missing
  budget never turns into unlimited spending;
* anyone can create an account (`AUTH_SIGNUPS=open`), or `MINIMUM_AGE` is under 18
  (docs/DEPLOYMENT.md#beta-access).

`production` also refuses a database connection whose TLS certificate isn't verified (`sslmode` must be
`verify-full` or `verify-ca`), and a changed Groq endpoint (`GROQ_API_BASE` or `GROQ_BASE_URL`, which the
isolated test stack uses for its scripted stand-in).

Both also protect the deletion ledger (app.services.ledger_guard) and provision no schema at startup. Reasons
are short codes, safe to log; no value is printed.
"""
import os
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

from app.config import settings

PROTECTED = ("staging", "production")
LOOPBACK = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
VERIFIED_TLS = {"verify-full", "verify-ca"}
GROQ_ENDPOINT_VARIABLES = ("GROQ_API_BASE", "GROQ_BASE_URL")
TRACING_VARIABLES = tuple(f"{prefix}_{name}" for prefix in ("LANGSMITH", "LANGCHAIN") for name in ("TRACING_V2", "TRACING"))
OFF = ("", "0", "false", "no", "off")
# Budgets that must be finite wherever real money can be spent. Spoken replies (TTS) are refused outright.
REQUIRED_BUDGETS = ("usage_daily_chat_turns", "usage_global_daily_chat_turns", "usage_daily_chat_tokens",
                    "usage_global_daily_chat_tokens", "usage_daily_voice_notes", "usage_global_daily_voice_notes",
                    "relax_story_global_daily_limit", "relax_story_global_daily_attempts")
ADULT_AGE = 18


class DeploymentConfigError(RuntimeError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__(f"SAATHI_ENVIRONMENT={settings.saathi_environment} refuses these settings: "
                         f"{', '.join(problems)} (docs/DEPLOYMENT.md#configuration).")


def protected_environment() -> bool:
    return settings.saathi_environment in PROTECTED


def problems() -> list[str]:
    if not protected_environment():
        return []
    found = []
    production = settings.saathi_environment == "production"
    try:
        url = make_url(settings.database_url)
        backend = url.get_backend_name()
    except Exception:
        url, backend = None, "invalid"
    if backend != "postgresql":
        found.append("database_not_postgresql")
    elif production and url.query.get("sslmode") not in VERIFIED_TLS:
        found.append("database_tls_not_verified")
    if not settings.auth_cookie_secure:
        found.append("auth_cookie_not_secure")
    if not settings.cors_origins:
        found.append("cors_origins_empty")
    for origin in settings.cors_origins:
        parts = urlsplit(origin)
        if parts.scheme != "https" or not parts.hostname:
            found.append("cors_origin_not_https")
            break
        if production and parts.hostname in LOOPBACK:
            found.append("cors_origin_local")
            break
    if settings.db_auto_migrate:
        found.append("db_auto_migrate_on")
    if settings.tts_enabled:
        found.append("tts_enabled")
    if settings.voice_lounge_enabled:
        found.append("voice_lounge_enabled")
    if any(os.environ.get(name, "").strip().lower() not in OFF for name in TRACING_VARIABLES):
        found.append("tracing_enabled")
    if production and any(os.environ.get(name, "").strip() for name in GROQ_ENDPOINT_VARIABLES):
        found.append("groq_endpoint_changed")
    if not settings.usage_limits_enabled:
        found.append("usage_limits_off")
    else:
        found.extend(f"budget_unlimited:{name.upper()}" for name in REQUIRED_BUDGETS if not getattr(settings, name))
    if settings.auth_signups != "invite":
        found.append("signups_open")
    if settings.minimum_age < ADULT_AGE:
        found.append("minimum_age_below_18")
    return found


def enforce() -> None:
    if found := problems():
        raise DeploymentConfigError(found)
