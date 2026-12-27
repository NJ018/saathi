"""deploy/supabase/update_email_templates.py against a stand-in for the Supabase Management API on 127.0.0.1.
Nothing reaches Supabase: the stand-in holds a fake configuration with a fake SMTP password, and the script is
run as a separate process exactly as an operator would run it (docs/REBRANDING.md#supabase-email-text)."""
import json
import os
import stat
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "supabase" / "update_email_templates.py"
REF = "abcdefghijklmnopqrst"
TOKEN = "stand-in-token-not-a-credential"
SECRET = "stand-in-smtp-password"
OLD = {"mailer_subjects_magic_link": "Your Saathi code", "mailer_templates_magic_link_content": "<p>{{ .Token }}</p>",
       "mailer_subjects_confirmation": "Confirm Saathi", "mailer_templates_confirmation_content": "<p>{{ .Token }}</p>"}


@pytest.fixture
def standin():
    state = {"config": {**OLD, "smtp_host": "", "smtp_pass": SECRET, "site_url": "http://localhost:5173"},
             "refuse": None, "patches": []}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def allowed(self):
            if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                self.reply(401, {"message": "Unauthorized"})
                return False
            if self.path != f"/v1/projects/{REF}/config/auth":
                self.reply(404, {"message": "Not found"})
                return False
            return True

        def do_GET(self):
            if self.allowed():
                self.reply(200, state["config"])

        def do_PATCH(self):
            if not self.allowed():
                return
            if state["refuse"]:
                self.reply(403, state["refuse"])
                return
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["patches"].append(body)
            state["config"].update(body)
            self.reply(200, state["config"])

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    state["base"] = f"http://127.0.0.1:{server.server_address[1]}/v1"
    yield state
    server.shutdown()
    server.server_close()


def run(standin, cwd, *args, token=TOKEN, ref=REF, typed=None):
    env = {k: v for k, v in os.environ.items() if k != "SUPABASE_ACCESS_TOKEN"}
    env["SUPABASE_ACCESS_TOKEN"] = token
    result = subprocess.run([sys.executable, str(SCRIPT), "--project-ref", ref, "--api-base", standin["base"], *args],
                            cwd=cwd, env=env, input=typed, capture_output=True, text=True, timeout=60)
    return result.returncode, result.stdout + result.stderr


def test_a_dry_run_reads_and_changes_nothing(standin, tmp_path):
    code, out = run(standin, tmp_path)
    assert code == 0 and "Nothing was changed" in out and "mentions Saathi" in out
    assert standin["patches"] == [] and list(tmp_path.iterdir()) == []


def test_apply_backs_up_only_the_template_fields_updates_and_verifies(standin, tmp_path):
    code, out = run(standin, tmp_path, "--apply", "--yes", "--sender-name", "JoySide AI")
    assert code == 0 and "Checked: Supabase now returns exactly what was sent." in out
    assert "Skipping the sender name" in out, "the built-in email service's sender can't be renamed"
    [patch] = standin["patches"]
    assert set(patch) == set(OLD) and patch["mailer_subjects_magic_link"] == "Your JoySide AI sign-in code"
    assert all("{{ .Token }}" in patch[field] and "ConfirmationURL" not in patch[field]
               for field in ("mailer_templates_magic_link_content", "mailer_templates_confirmation_content"))
    [backup] = list(tmp_path.glob("supabase-email-templates-backup-*.json"))
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    saved = json.loads(backup.read_text())
    assert saved["project_ref"] == REF and saved["fields"] == OLD, "only the fields being changed are saved"
    assert SECRET not in out + backup.read_text() and TOKEN not in out + backup.read_text()

    code, out = run(standin, tmp_path)
    assert code == 0 and "already match" in out

    code, out = run(standin, tmp_path, "--restore", str(backup), "--yes")
    assert code == 0 and "Restored." in out
    assert {field: standin["config"][field] for field in OLD} == OLD


def test_a_refused_confirmation_changes_nothing_and_writes_no_backup(standin, tmp_path):
    code, out = run(standin, tmp_path, "--apply", typed="not-the-ref\n")
    assert code == 1 and "Not confirmed. Nothing was changed." in out
    assert standin["patches"] == [] and list(tmp_path.iterdir()) == []


def test_a_restore_for_another_project_is_refused(standin, tmp_path):
    backup = tmp_path / "other.json"
    backup.write_text(json.dumps({"project_ref": "zzzzzzzzzzzzzzzzzzzz", "fields": OLD}))
    code, out = run(standin, tmp_path, "--restore", str(backup), "--yes")
    assert code == 1 and "another project" in out and standin["patches"] == []


@pytest.mark.parametrize("token,ref,refusal,expected", [
    ("wrong-token", REF, None, "HTTP 401"),
    (TOKEN, "zzzzzzzzzzzzzzzzzzzz", None, "HTTP 404"),
    (TOKEN, REF, {"code": "entitlement_required", "message": "Upgrade"}, "entitlement_required"),
    (TOKEN, "Not A Ref", None, "doesn't look like a project ref"),
])
def test_refusals_are_explained_and_change_nothing(standin, tmp_path, token, ref, refusal, expected):
    standin["refuse"] = refusal
    code, out = run(standin, tmp_path, "--apply", "--yes", token=token, ref=ref)
    assert code == 1 and expected in out and standin["patches"] == []
    assert SECRET not in out and TOKEN not in out
