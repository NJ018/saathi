#!/usr/bin/env bash
# The production-like container test (docs/DEPLOYMENT.md#local-container-testing), from the repository root:
#
#   bash deploy/tests/run.sh           # build, test, then remove the stack
#   bash deploy/tests/run.sh --keep    # leave the stack running at https://localhost:8443 afterwards
#
# It touches only Docker objects named saathi-prodtest*: it starts from a clean stack, runs the production
# migration and ledger steps the runbook gives, then the smoke test and (if Chrome is installed) the browser
# check. Nothing is pruned, and no other container, image, network or volume is changed.
set -euo pipefail

root="$(cd "$(dirname "$0")/../.." && pwd)"
compose=(docker compose -f "$root/deploy/compose.test.yaml" --project-directory "$root/deploy")
ledger_volume=saathi-prodtest-ledger
keep=false
[[ "${1:-}" == "--keep" ]] && keep=true

step() { printf '\n== %s\n' "$*"; }
cleanup() {
  if [[ "$keep" == false ]]; then
    step "Removing the saathi-prodtest stack and its volumes"
    "${compose[@]}" down --volumes --remove-orphans > /dev/null 2>&1 || true
    docker volume rm "$ledger_volume" > /dev/null 2>&1 || true
    # Only the tags this run made: the release images deploy.sh --build names, and the drill's tools image.
    docker image ls --format '{{.Repository}}:{{.Tag}}' | grep -E '^saathi-(backend|web):local-' \
      | while read -r tag; do docker image rm "$tag" > /dev/null 2>&1 || true; done
  fi
}

docker info > /dev/null
step "Disk before: $(df -h / | awk 'NR == 2 {print $4}') free"

step "Starting clean (saathi-prodtest objects only)"
"${compose[@]}" down --volumes --remove-orphans > /dev/null 2>&1 || true
docker volume rm "$ledger_volume" > /dev/null 2>&1 || true
trap cleanup EXIT

step "Building the production images"
"${compose[@]}" build backend web

step "Provisioning the ledger volume (the operator's step: Compose never creates it)"
docker volume create "$ledger_volume" > /dev/null

step "Database and scripted Groq"
"${compose[@]}" up -d --wait postgres scripted-groq

step "Migrating the schema and checkpoint tables (python -m app.db.migrate)"
"${compose[@]}" run --rm --no-deps backend python -m app.db.migrate

step "Initialising the ledger (python -m app.accounts ledger init)"
"${compose[@]}" run --rm --no-deps backend python -m app.accounts ledger init --deployment saathi-prodtest --backend-stopped
"${compose[@]}" run --rm --no-deps backend python -m app.accounts ledger check

step "Starting the backend and Caddy"
"${compose[@]}" up -d --wait backend web

status=0
step "Container smoke test"
python3 "$root/deploy/tests/smoke.py" || status=$?

chrome="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
[[ -x "$chrome" ]] || chrome="$(command -v google-chrome || command -v chromium || true)"
if [[ -n "$chrome" ]]; then
  step "Browser check through Caddy"
  CHROME="$chrome" node "$root/deploy/tests/browser.mjs" || status=$((status + $?))
else
  step "Browser check skipped: no Chrome or Chromium found"
fi

step "Operations scripts: an update with deploy.sh, a backup and a restore drill (deploy/ops)"
ops_status=0
bash "$root/deploy/tests/ops.sh" || ops_status=$?
status=$((status + ops_status))

step "Disk after: $(df -h / | awk 'NR == 2 {print $4}') free"
exit "$status"
