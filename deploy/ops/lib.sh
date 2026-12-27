# Shared helpers for the operations scripts in deploy/ops (docs/DEPLOYMENT.md#operations-scripts). Sourced, not run.
#
# Every script works on the production Compose project in deploy/ by default. These variables point it
# elsewhere (the container test does, for its isolated stack):
#   SAATHI_COMPOSE_FILE   the Compose file             (default: deploy/compose.yaml)
#   SAATHI_ENV_FILE       the backend's settings file   (default: deploy/production.env)
#   SAATHI_STATE_DIR      releases and backup records   (default: deploy/state)
# Nothing here prints a secret: settings are read by the containers, never echoed.

set -euo pipefail

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE_FILE="${SAATHI_COMPOSE_FILE:-$DEPLOY_DIR/compose.yaml}"
ENV_FILE="${SAATHI_ENV_FILE:-$DEPLOY_DIR/production.env}"
STATE_DIR="${SAATHI_STATE_DIR:-$DEPLOY_DIR/state}"
# Compose reads deploy/.env, then the release this host runs (deploy/state/release.env, written by deploy.sh and
# rollback.sh), so a plain restart keeps the deployed images. Use deploy/ops/compose.sh for other Compose commands.
compose_env=()
[[ -f "$DEPLOY_DIR/.env" ]] && compose_env+=(--env-file "$DEPLOY_DIR/.env")
[[ -f "$STATE_DIR/release.env" ]] && compose_env+=(--env-file "$STATE_DIR/release.env")
COMPOSE=(docker compose --project-directory "$DEPLOY_DIR" ${compose_env[@]+"${compose_env[@]}"} -f "$COMPOSE_FILE")

step() { printf '\n== %s\n' "$*"; }
note() { printf '   %s\n' "$*"; }
die() { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }

# A setting: the environment first, then the deployed release (deploy/state/release.env, for the image names),
# then deploy/.env (Compose's own file), then the default. Files are read without running them as shell code.
compose_setting() {
  local name="$1" default="${2:-}" file value=""
  if [[ -n "${!name:-}" ]]; then printf '%s' "${!name}"; return; fi
  for file in "$STATE_DIR/release.env" "$DEPLOY_DIR/.env"; do
    [[ -f "$file" ]] || continue
    value="$(sed -n "s/^${name}=//p" "$file" | tail -n 1)"
    value="${value%\"}"; value="${value#\"}"
    [[ -n "$value" ]] && break
  done
  printf '%s' "${value:-$default}"
}

# Destructive or irreversible steps ask for a typed phrase. SAATHI_CONFIRM=<phrase> answers non-interactively.
confirm() {
  local phrase="$1" what="$2" answer="${SAATHI_CONFIRM:-}"
  printf '\n%s\nType "%s" to continue: ' "$what" "$phrase"
  if [[ -z "$answer" ]]; then read -r answer; else printf '%s (from SAATHI_CONFIRM)\n' "$answer"; fi
  [[ "$answer" == "$phrase" ]] || die "not confirmed; nothing was changed by this step"
}

file_mode() { stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1"; }

ledger_volume() { compose_setting SAATHI_LEDGER_VOLUME saathi-deletion-ledger; }
backend_image() { compose_setting SAATHI_BACKEND_IMAGE saathi-backend:local; }

# Checks that need nothing to be running. Stops on the first problem, before anything is changed.
preflight() {
  command -v docker > /dev/null || die "docker is not installed"
  docker info > /dev/null 2>&1 || die "the Docker engine is not running, or this user can't reach it"
  docker compose version > /dev/null 2>&1 || die "Docker Compose v2 is missing"
  [[ -f "$COMPOSE_FILE" ]] || die "no Compose file at $COMPOSE_FILE"
  [[ -f "$ENV_FILE" ]] || die "no settings file at $ENV_FILE (copy production.env.example and fill it in)"
  local mode; mode="$(file_mode "$ENV_FILE")"
  [[ "$mode" == 600 || "$mode" == 400 ]] || die "$ENV_FILE is mode $mode; run: chmod 600 $ENV_FILE"
  docker volume inspect "$(ledger_volume)" > /dev/null 2>&1 \
    || die "the ledger volume $(ledger_volume) doesn't exist (docs/DEPLOYMENT.md#first-deployment)"
  local free_kb; free_kb="$(df -Pk "$DEPLOY_DIR" | awk 'NR == 2 {print $4}')"
  (( free_kb > 2 * 1024 * 1024 )) || die "less than 2 GB free on the disk holding $DEPLOY_DIR"
}

# A one-off backend container with the deployment's settings, volume and secrets; nothing else starts.
backend_run() { "${COMPOSE[@]}" run --rm --no-deps -T backend "$@"; }

# The backend's own readiness, asked from inside its container (Caddy isn't needed).
backend_ready() {
  "${COMPOSE[@]}" exec -T backend python -c "import sys, urllib.request
try:
    sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=5).status != 200)
except Exception:
    sys.exit(1)" > /dev/null 2>&1
}

wait_ready() {
  local seconds="${1:-120}" waited=0
  until backend_ready; do
    (( waited >= seconds )) && return 1
    sleep 3; waited=$((waited + 3))
  done
}

# The schema revision the database is at, and the one an image expects (they must match for it to start).
database_revision() {
  backend_run python -c "import asyncio
from app.db.migrate import current_revision
print(asyncio.run(current_revision()) or 'none')" | tail -n 1
}

image_revision() {
  docker run --rm --entrypoint python "$1" -c "from app.db.migrate import head_revision; print(head_revision())" | tail -n 1
}

# Log lines that need the operator (logs.sh --alerts and healthcheck.sh).
ALERT_PATTERN='"level": "(CRITICAL|ERROR)"|deletion_ledger_refused|account_deletion_ledger_corrupt|readiness_failed|provider_busy|provider_spend_blocked|provider_auth_failed|provider_rate_limited|Traceback'

record() { mkdir -p "$STATE_DIR"; chmod 700 "$STATE_DIR"; printf '%s\n' "$2" > "$STATE_DIR/$1"; }
record_release() {
  local release="$1" backend="$2" web="$3"
  [[ -n "$(recorded current-release)" && "$(recorded current-release)" != "$release" ]] \
    && record previous-release "$(recorded current-release)"
  record current-release "$release"
  record release.env "SAATHI_BACKEND_IMAGE=$backend
SAATHI_WEB_IMAGE=$web"
}
recorded() { cat "$STATE_DIR/$1" 2>/dev/null || true; }
