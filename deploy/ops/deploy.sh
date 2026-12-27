#!/usr/bin/env bash
# Deploy a release of JoySide AI on this host: the first deployment or an update (docs/DEPLOYMENT.md#releases).
#
#   deploy/ops/deploy.sh RELEASE            # an update to the images tagged RELEASE (a commit SHA)
#   deploy/ops/deploy.sh --first RELEASE    # the first deployment: also initialises the deletion ledger
#   deploy/ops/deploy.sh --build            # build the images on this host instead of pulling them
#
# Images are ${SAATHI_REGISTRY}/joyside-ai-backend:RELEASE and joyside-ai-web:RELEASE, built by the Release
# workflow (.github/workflows/release.yml). SAATHI_REGISTRY defaults to ghcr.io/nj018.
#
# In order, stopping at the first problem: checks (files, permissions, ledger volume, disk, the new image's
# settings), a backup (deploy/ops/backup.sh; not on --first), the old backend stopped, `python -m app.db.migrate`,
# the ledger initialised (--first, after a typed confirmation) and checked, the new containers started and
# ready, and smoke checks through Caddy. It never runs a downgrade, never deletes a volume, and never prunes.
source "$(dirname "$0")/lib.sh"

first=false build=false release=""
while (( $# )); do
  case "$1" in
    --first) first=true ;;
    --build) build=true ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    -*) die "unknown option $1" ;;
    *) release="$1" ;;
  esac
  shift
done
[[ "$build" == true || -n "$release" ]] || die "give a RELEASE (the commit SHA the Release workflow built) or --build"

registry="$(compose_setting SAATHI_REGISTRY ghcr.io/nj018)"
if [[ "$build" == true ]]; then
  release="local-$(git -C "$DEPLOY_DIR" rev-parse --short=12 HEAD 2>/dev/null || date -u +%Y%m%d%H%M%S)"
  export SAATHI_BACKEND_IMAGE="saathi-backend:$release" SAATHI_WEB_IMAGE="saathi-web:$release"
else
  [[ "$release" =~ ^[0-9a-f]{7,40}$ ]] || die "RELEASE should be a commit SHA, as the Release workflow tags images"
  export SAATHI_BACKEND_IMAGE="$registry/joyside-ai-backend:$release" SAATHI_WEB_IMAGE="$registry/joyside-ai-web:$release"
fi

step "Checks before changing anything"
preflight
domain="$(compose_setting SAATHI_DOMAIN)"
[[ -n "$domain" ]] || die "set SAATHI_DOMAIN in deploy/.env"
[[ -f "$DEPLOY_DIR/secrets/database-ca.crt" || -n "${SAATHI_DATABASE_CA_FILE:-}" ]] \
  || note "no deploy/secrets/database-ca.crt: Compose will refuse unless SAATHI_DATABASE_CA_FILE points to the CA"

step "Getting the images for $release"
if [[ "$build" == true ]]; then
  "${COMPOSE[@]}" build backend web
else
  "${COMPOSE[@]}" pull backend web
fi

step "Checking the new image's settings (it refuses unsafe or missing ones, naming codes only)"
backend_run python -c "from app import deployment; deployment.enforce(); print('settings ok')"
wanted="$(image_revision "$SAATHI_BACKEND_IMAGE")"
note "this release expects schema revision $wanted"

if [[ "$first" == true ]]; then
  [[ -z "$(recorded current-release)" ]] || die "a release is already recorded in $STATE_DIR; this isn't a first deployment"
else
  current="$(database_revision)"
  note "the database is at revision $current"
  step "Backing up the database and the ledger first"
  "$(dirname "$0")/backup.sh"
fi

step "Stopping the old backend (requests in flight finish; Caddy answers 502 for the API meanwhile)"
"${COMPOSE[@]}" stop -t 40 backend || true

step "Migrating the schema and checkpoint tables"
backend_run python -m app.db.migrate

if [[ "$first" == true ]]; then
  deployment_name="$(compose_setting SAATHI_DEPLOYMENT_NAME saathi-production)"
  confirm "initialise $deployment_name" \
    "This creates the deletion ledger on volume $(ledger_volume) and binds this database to it, once, for good."
  backend_run python -m app.accounts ledger init --deployment "$deployment_name" --backend-stopped
fi
step "Checking the ledger (read-only)"
backend_run python -m app.accounts ledger check

step "Starting the new containers"
"${COMPOSE[@]}" up -d --wait --wait-timeout 180 backend web || die "the containers didn't turn healthy: deploy/ops/logs.sh"
wait_ready 60 || die "the backend isn't ready: deploy/ops/logs.sh --alerts"

step "Smoke checks through Caddy (https://$domain)"
"$(dirname "$0")/smoke.sh" "https://$domain"

record_release "$release" "$SAATHI_BACKEND_IMAGE" "$SAATHI_WEB_IMAGE"
step "Deployed $release (schema $wanted)"
