#!/usr/bin/env bash
# The operations scripts (deploy/ops) run for real against the isolated test stack, by deploy/tests/run.sh once
# the smoke and browser checks have passed: an update with deploy.sh (checks, backup, stop, migrate, ledger
# check, start, smoke checks through Caddy), then a restore drill of the backup it took, then a rollback to the
# same schema and a refused rollback to an image expecting another schema. Synthetic data, scripted Groq, a
# throwaway age key; nothing outside the saathi-prodtest stack and the drill's own throwaway objects is touched.
set -euo pipefail

root="$(cd "$(dirname "$0")/../.." && pwd)"
compose=(docker compose -f "$root/deploy/compose.test.yaml" --project-directory "$root/deploy")
work="$(mktemp -d "${TMPDIR:-/tmp}/saathi-prodtest-ops.XXXXXX")"
trap 'rm -rf "$work"' EXIT
failures=0
pass() { printf 'PASS  %s\n' "$1"; }
fail() { printf 'FAIL  %s\n' "$1"; failures=$((failures + 1)); }

"${compose[@]}" --profile tools build tools > /dev/null
docker run --rm --entrypoint age-keygen saathi-prodtest-tools > "$work/identity.txt" 2> /dev/null
chmod 600 "$work/identity.txt"
cp "$root/deploy/test.env" "$work/test.env" && chmod 600 "$work/test.env"

export SAATHI_COMPOSE_FILE="$root/deploy/compose.test.yaml" SAATHI_ENV_FILE="$work/test.env" SAATHI_STATE_DIR="$work/state"
export SAATHI_LEDGER_VOLUME=saathi-prodtest-ledger SAATHI_DOMAIN=localhost:8443 SAATHI_DB_NETWORK=saathi-prodtest_app
export SAATHI_PG_IMAGE=saathi-prodtest-tools SAATHI_BACKUP_DIR="$work/backups" SAATHI_BACKUP_KEEP_DAYS=7
export SAATHI_BACKUP_RECIPIENT="$(sed -n 's/^# public key: //p' "$work/identity.txt")"
export SAATHI_BACKUP_IDENTITY="$work/identity.txt"
export SAATHI_AGE="docker run --rm -i -v $work:$work:ro --entrypoint age saathi-prodtest-tools"
export SAATHI_SMOKE_CACERT="$work/root.crt"
"${compose[@]}" cp web:/data/caddy/pki/authorities/local/root.crt "$SAATHI_SMOKE_CACERT" > /dev/null

if bash "$root/deploy/ops/deploy.sh" --build > "$work/deploy.log" 2>&1; then
  pass "deploy.sh --build: an update with a backup, the migration step, the ledger check and smoke checks"
else
  fail "deploy.sh --build"; tail -n 40 "$work/deploy.log"
fi
grep -E '^(PASS|FAIL)  ' "$work/deploy.log" | sed 's/^/      /' || true
release="$(cat "$work/state/current-release" 2>/dev/null || true)"
[[ "$release" == local-* ]] && pass "the release is recorded ($release)" || fail "no release recorded"

backup="$(ls "$work/backups"/joyside-ai-*.manifest 2>/dev/null | tail -n 1)"
backup="${backup%.manifest}"
if [[ -n "$backup" ]] && ! grep -q 'DATABASE_URL\|saathi-prodtest-only' "$work/backups"/* 2>/dev/null \
   && [[ "$(stat -c '%a' "$backup.database.dump.age" 2>/dev/null || stat -f '%Lp' "$backup.database.dump.age")" == 600 ]]; then
  pass "the backup is encrypted, private to its owner and holds no plain secret"
else
  fail "the backup's files"
fi

if [[ -n "$backup" ]] && bash "$root/deploy/ops/restore-drill.sh" "$backup" > "$work/drill.log" 2>&1; then
  pass "restore-drill.sh: the backup restores to a throwaway database and ledger, and reconciles"
else
  fail "restore-drill.sh"; tail -n 40 "$work/drill.log"
fi
leftovers="$(docker ps -a --format '{{.Names}}' | grep -c '^joyside-drill-' || true)$(docker volume ls -q | grep -c '^joyside-drill-' || true)"
[[ "$leftovers" == 00 ]] && pass "the drill removed everything it created" || fail "the drill left objects behind ($leftovers)"

if SAATHI_CONFIRM="roll back to $release" bash "$root/deploy/ops/rollback.sh" "$release" > "$work/rollback.log" 2>&1; then
  pass "rollback.sh to a release with the same schema replaces the containers and passes the smoke checks"
else
  fail "rollback.sh"; tail -n 30 "$work/rollback.log"
fi

# An image that expects another schema revision: the production image with an extra, empty migration.
docker tag "saathi-web:$release" saathi-web:local-otherschema
docker build -q -t saathi-backend:local-otherschema - > /dev/null <<DOCKERFILE
FROM saathi-backend:$release
USER root
RUN printf 'revision = "9999_drill"\ndown_revision = "%s"\nbranch_labels = None\ndepends_on = None\ndef upgrade():\n    pass\ndef downgrade():\n    pass\n' \
    "\$(python -c 'from app.db.migrate import head_revision; print(head_revision())')" > /app/app/db/migrations/versions/9999_drill.py
USER saathi:saathi
DOCKERFILE
if SAATHI_CONFIRM="roll back to local-otherschema" bash "$root/deploy/ops/rollback.sh" local-otherschema > "$work/refused.log" 2>&1; then
  fail "rollback.sh to an image expecting another schema was not refused"
elif grep -q "Roll forward instead" "$work/refused.log" && [[ "$(docker inspect --format '{{.Config.Image}}' \
       "$("${compose[@]}" ps -q backend)")" == "saathi-backend:$release" ]]; then
  pass "rollback.sh refuses an image that expects another schema, before changing anything"
else
  fail "rollback.sh refusal"; tail -n 20 "$work/refused.log"
fi
docker image rm saathi-backend:local-otherschema saathi-web:local-otherschema > /dev/null 2>&1 || true

# Put the stack back on the images run.sh built, so its cleanup and any --keep session see them.
SAATHI_BACKEND_IMAGE= SAATHI_WEB_IMAGE= "${compose[@]}" up -d --wait backend web > /dev/null 2>&1 || true

printf '\n%s\n' "$( (( failures == 0 )) && echo "All operations checks passed." || echo "$failures operations checks failed.")"
exit "$failures"
