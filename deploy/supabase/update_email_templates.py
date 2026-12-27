#!/usr/bin/env python3
"""Update the Supabase Auth email templates for JoySide AI: "Magic Link" and "Confirm signup".

Run it yourself, in your own terminal. It uses only Python's standard library. Your access token is read
from the environment (or asked for without echo), never written anywhere and never printed.

    # 1. Create a personal access token at https://supabase.com/dashboard/account/tokens
    #    (it needs auth config read and write), then, in this terminal only:
    read -s SUPABASE_ACCESS_TOKEN && export SUPABASE_ACCESS_TOKEN

    # 2. See what would change (reads only):
    python3 deploy/supabase/update_email_templates.py --project-ref YOUR_PROJECT_REF

    # 3. Back up the current templates, update them and check the result:
    python3 deploy/supabase/update_email_templates.py --project-ref YOUR_PROJECT_REF --apply

    # To undo, with the backup file step 3 wrote:
    python3 deploy/supabase/update_email_templates.py --project-ref YOUR_PROJECT_REF --restore supabase-email-templates-backup-....json

The project ref is the part before ".supabase.co" in SUPABASE_URL. Add --sender-name "JoySide AI" to rename the
sender too; that only works with custom SMTP, and the script skips it otherwise. Only the template fields named
below (and the sender name, if asked) are ever read out, saved or changed: the rest of the auth configuration,
which may hold secrets such as an SMTP password, is never printed or stored.

Backups are written to the current folder (Git ignores them). Background: docs/REBRANDING.md#supabase-email-text.
Tested offline against a stand-in API by backend/tests/test_supabase_email_templates.py.

API: GET and PATCH https://api.supabase.com/v1/projects/{ref}/config/auth (Supabase Management API).
"""
import argparse
import datetime
import getpass
import json
import os
import re
import secrets
import sys
import urllib.error
import urllib.request

API_BASE = "https://api.supabase.com/v1"
# One email for every code: signing in, and confirming it's you before a sensitive action (Settings asks for one
# before a download of your data, signing out other sessions, deleting server context or deleting the account).
SUBJECT = "Your JoySide AI code"
CONTENT = (
    "<h2>Your JoySide AI code</h2>\n"
    "<p>Enter this code in JoySide AI to sign in, or to confirm it's you:</p>\n"
    '<p style="font-size: 24px; letter-spacing: 4px;"><strong>{{ .Token }}</strong></p>\n'
    "<p>The code expires soon and works once. If you didn't ask for it, you can ignore this email: "
    "nobody can use it without access to your inbox.</p>\n"
)
TEMPLATES = {
    "Magic Link": ("mailer_subjects_magic_link", "mailer_templates_magic_link_content"),
    "Confirm signup": ("mailer_subjects_confirmation", "mailer_templates_confirmation_content"),
}
TEMPLATE_FIELDS = [field for pair in TEMPLATES.values() for field in pair]
SENDER_FIELD = "smtp_sender_name"


class Failure(Exception):
    pass


def call(method: str, url: str, token: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/json", "Content-Type": "application/json",
        "User-Agent": "email-template-updater/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            text = response.read().decode() or "{}"
            return json.loads(text)
    except urllib.error.HTTPError as error:
        raise Failure(explain(error)) from None
    except urllib.error.URLError as error:
        raise Failure(f"Couldn't reach the Supabase Management API ({error.reason}).") from None


def explain(error: urllib.error.HTTPError) -> str:
    try:
        detail = json.loads(error.read().decode() or "{}")
    except ValueError:
        detail = {}
    message = str(detail.get("message") or detail.get("error") or detail.get("msg") or "")[:300]
    code = str(detail.get("code") or detail.get("error_code") or "")
    if "entitlement_required" in (code + message):
        return ("Supabase refused: entitlement_required. On the Free plan, projects created on or after 3 June 2026 "
                "can't change email templates while they use the built-in email service. Set up custom SMTP "
                "(Authentication > Emails > SMTP Settings) or upgrade the plan, then run this again. Nothing was changed.")
    hints = {401: "The access token was refused: it may be wrong, expired or revoked.",
             403: "The access token isn't allowed to do this. It needs auth config read and write permission.",
             404: "No project with that ref was found for this token. Check the ref (the part before .supabase.co).",
             429: "Supabase is rate limiting requests. Wait a minute and run it again."}
    return f"HTTP {error.code}. {hints.get(error.code, 'The request failed.')}" + (f" Supabase said: {message}" if message else "")


def pick(config: dict, fields: list[str]) -> dict:
    return {field: config.get(field) for field in fields}


def describe(label: str, subject, content) -> str:
    content = content or ""
    notes = []
    notes.append("has {{ .Token }}" if "{{ .Token }}" in content else "NO {{ .Token }}")
    if "{{ .ConfirmationURL }}" in content:
        notes.append("has a sign-in link")
    if re.search(r"saathi", f"{subject} {content}", re.I):
        notes.append("mentions Saathi")
    return f"  {label}: subject {subject!r}; body {len(content)} characters ({', '.join(notes)})"


def planned(config: dict, sender_name: str | None) -> dict:
    change = {}
    for subject_field, content_field in TEMPLATES.values():
        change[subject_field] = SUBJECT
        change[content_field] = CONTENT
    if sender_name:
        if config.get("smtp_host"):
            change[SENDER_FIELD] = sender_name
        else:
            print(f"Skipping the sender name: this project uses Supabase's built-in email service, whose sender "
                  f"can't be renamed. It needs custom SMTP first.")
    return change


def check_templates(change: dict) -> None:
    for subject_field, content_field in TEMPLATES.values():
        content = change.get(content_field, "")
        if content and ("{{ .Token }}" not in content or "{{ .ConfirmationURL }}" in content):
            raise Failure(f"Refusing to send {content_field}: the app signs in with a code, so the body must contain "
                          "{{ .Token }} and no {{ .ConfirmationURL }} link.")


def confirm(ref: str) -> None:
    answer = input(f"Type the project ref ({ref}) to change its live email templates: ").strip()
    if answer != ref:
        raise Failure("Not confirmed. Nothing was changed.")


def verify(url: str, token: str, change: dict) -> None:
    after = call("GET", url, token)
    wrong = [field for field, value in change.items() if after.get(field) != value]
    if wrong:
        raise Failure(f"Supabase answered, but these fields don't read back as sent: {', '.join(wrong)}. "
                      "Check them in the dashboard (Authentication > Emails > Templates).")
    print("Checked: Supabase now returns exactly what was sent.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--project-ref", required=True, help="the part before .supabase.co in SUPABASE_URL")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="back up, update and verify (default: show the plan only)")
    mode.add_argument("--restore", metavar="BACKUP_JSON", help="put back the templates saved in a backup file")
    parser.add_argument("--sender-name", help='also set the sender name, e.g. "JoySide AI" (custom SMTP only)')
    parser.add_argument("--yes", action="store_true", help="don't ask for the typed confirmation")
    parser.add_argument("--api-base", default=API_BASE, help=argparse.SUPPRESS)   # for testing against a stand-in
    options = parser.parse_args()

    ref = options.project_ref.strip()
    if not re.fullmatch(r"[a-z0-9]{10,40}", ref):
        print("That doesn't look like a project ref: use the lowercase letters and digits before .supabase.co.")
        return 1
    token = os.environ.get("SUPABASE_ACCESS_TOKEN", "").strip() or getpass.getpass("Supabase access token (not shown): ").strip()
    if not token:
        print("No access token given. Nothing was read or changed.")
        return 1
    url = f"{options.api_base.rstrip('/')}/projects/{ref}/config/auth"

    try:
        current = call("GET", url, token)
        print("Current templates:")
        for label, (subject_field, content_field) in TEMPLATES.items():
            print(describe(label, current.get(subject_field), current.get(content_field)))
        print(f"  Custom SMTP: {'yes' if current.get('smtp_host') else 'no (built-in email service)'}"
              + (f"; sender name {current.get(SENDER_FIELD)!r}" if current.get("smtp_host") else ""))
        if current.get("mailer_autoconfirm"):
            print("  Note: email confirmations are off for this project, so Supabase may not send the "
                  "Confirm signup email at all; the Magic Link template is the one people receive.")

        if options.restore:
            with open(options.restore) as file:
                saved = json.load(file)
            if saved.get("project_ref") != ref:
                raise Failure("That backup was made for another project. Nothing was changed.")
            change = {k: v for k, v in saved.get("fields", {}).items() if k in TEMPLATE_FIELDS + [SENDER_FIELD] and v is not None}
            if not change:
                raise Failure("The backup holds no template fields. Nothing was changed.")
            print(f"\nRestoring {len(change)} field(s) from {options.restore}.")
            if not options.yes:
                confirm(ref)
            call("PATCH", url, token, change)
            verify(url, token, change)
            print("Restored.")
            return 0

        change = planned(current, options.sender_name)
        check_templates(change)
        print(f"\nPlanned: both templates get the subject {SUBJECT!r} and this body:\n")
        print("    " + CONTENT.replace("\n", "\n    ").rstrip())
        if SENDER_FIELD in change:
            print(f"\n  and the sender name becomes {change[SENDER_FIELD]!r}.")
        if all(current.get(field) == value for field, value in change.items()):
            print("\nThe templates already match. Nothing to do.")
            return 0
        if not options.apply:
            print("\nNothing was changed. Run again with --apply to back up and update.")
            return 0

        if not options.yes:
            confirm(ref)
        # The backup is written once you've confirmed, just before the change, under a name no other run can take.
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = f"supabase-email-templates-backup-{ref}-{stamp}-{secrets.token_hex(3)}.json"
        descriptor = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as file:
            json.dump({"project_ref": ref, "saved_at": stamp, "fields": pick(current, list(change))}, file, indent=2)
        print(f"Saved the current values of the fields being changed to {backup} (only those fields).")
        call("PATCH", url, token, change)
        verify(url, token, change)
        print("Updated. Send yourself a sign-in code from the app to see the new email.")
        return 0
    except Failure as failure:
        print(failure)
        return 1
    except (OSError, ValueError) as error:
        print(f"Couldn't read or write a file: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
