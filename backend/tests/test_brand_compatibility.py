"""The product is called JoySide AI, but identifiers that existing sessions, checkpoints, ledgers, counters and
saved files already hold keep their original `saathi` spelling (docs/REBRANDING.md#preserved-technical-identifiers).
Renaming one would sign people out, disconnect remembered conversations, break the deletion ledger's chain,
reset usage counters or stop an old backup importing. This file fails if any of them changes."""
from hashlib import sha256

from app import main
from app.api import auth
from app.config import Settings, settings
from app.core import egress
from app.db import fence
from app.schemas.memories import ExportOut
from app.services import account_export, conversations, diary, moods, relax_stories, sessions, turns
from app.services.deletion_ledger import MARKER, genesis
from app.services.ledger_guard import DEFAULT_LEDGER_PATH


def test_the_session_cookie_keeps_its_name(monkeypatch):
    monkeypatch.setattr(settings, "auth_cookie_secure", True)
    assert auth.cookie_name() == "__Host-saathi_session"
    monkeypatch.setattr(settings, "auth_cookie_secure", False)
    assert auth.cookie_name() == "saathi_session"


def test_the_account_hint_and_deletion_token_headers_keep_their_names(local_client):
    with local_client() as client:
        assert client.get("/auth/me", headers={"X-Saathi-Account": "someone-else"}).status_code == 401
        assert client.get("/auth/me", headers={"X-Saathi-Account": "integration-user"}).status_code == 200
        answer = client.get("/account/deletion/status", headers={"X-Saathi-Deletion-Token": "x" * 43})
        assert answer.status_code == 404, "the token header is read (an unknown token), not ignored"


def test_stored_checkpoint_metadata_and_derived_keys_keep_their_names():
    assert (conversations.THREAD_KEY, conversations.GENERATION_KEY) == ("saathi_thread", "saathi_generation")
    assert turns.CRISIS_METADATA == "saathi_crisis"
    assert fence.account_key("u1") == "saathi-account:u1"
    assert sessions.handle_for("h") == sha256(b"saathi-session:h").hexdigest()[:24]
    assert relax_stories.RELAX_STORIES.provider == relax_stories.RELAX_STORY_DAILY_ATTEMPTS.provider == "saathi"


def test_the_deletion_ledger_keeps_its_marker_chain_and_path():
    assert MARKER == ".saathi-ledger"
    assert genesis("l1") == sha256(b"saathi-ledger-genesis:l1").hexdigest()
    assert DEFAULT_LEDGER_PATH == "/var/lib/saathi/ledger/deletions.log"


def test_export_and_backup_formats_keep_their_identifiers():
    assert diary.BACKUP_FORMAT == "saathi-diary" and moods.BACKUP_FORMAT == "saathi-moods"
    assert account_export.FORMAT == "saathi-server-export"
    assert ExportOut.model_fields["format"].default == "saathi-saved-details"


def test_environment_variables_and_the_default_database_keep_their_names():
    assert "saathi_environment" in Settings.model_fields
    assert egress.OFFLINE_ENV == "SAATHI_OFFLINE"
    assert Settings.model_fields["database_url"].default == "sqlite+aiosqlite:///./saathi.db"


def test_the_public_name_is_joyside_ai():
    assert main.app.title == "JoySide AI"
