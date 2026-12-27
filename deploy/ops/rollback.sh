#!/usr/bin/env bash
# Go back to an earlier release's images, only when it needs the schema the database already has
# (docs/DEPLOYMENT.md#rollback).
#
#   deploy/ops/rollback.sh            # to the release before this one (deploy/state/previous-release)
#   deploy/ops/rollback.sh RELEASE    # to a named release
#
# It refuses when the release expects another schema revision: the backend would refuse to start, and no
# downgrade is ever run automatically. Then roll forward with a fix instead, or restore a backup with the
# old release (restore-drill.sh first, then docs/DEPLOYMENT.md#backups-and-restore). The ledger is never
# rolled back.
source "$(dirname "$0")/lib.sh"

release="${1:-$(recorded previous-release)}"
[[ -n "$release" ]] || die "no previous release is recorded; name one"
registry="$(compose_setting SAATHI_REGISTRY ghcr.io/nj018)"
if [[ "$release" == local-* ]]; then
  backend="saathi-backend:$release" web="saathi-web:$release"
else
  backend="$registry/joyside-ai-backend:$release" web="$registry/joyside-ai-web:$release"
fi

step "Checks"
preflight
docker image inspect "$backend" > /dev/null 2>&1 || docker pull "$backend" > /dev/null || die "can't get $backend"
docker image inspect "$web" > /dev/null 2>&1 || docker pull "$web" > /dev/null || die "can't get $web"
current="$(database_revision)"
wanted="$(image_revision "$backend")"
note "database at $current; $release expects $wanted"
[[ "$current" == "$wanted" ]] || die "release $release needs schema $wanted, but the database is at $current. Roll forward instead."

confirm "roll back to $release" "This replaces the running containers with release $release (from $(recorded current-release))."
export SAATHI_BACKEND_IMAGE="$backend" SAATHI_WEB_IMAGE="$web"
step "Replacing the containers"
"${COMPOSE[@]}" up -d --wait --wait-timeout 180 backend web || die "the containers didn't turn healthy: deploy/ops/logs.sh"
wait_ready 60 || die "the backend isn't ready: deploy/ops/logs.sh --alerts"
"$(dirname "$0")/smoke.sh" "https://$(compose_setting SAATHI_DOMAIN)"
record_release "$release" "$backend" "$web"
step "Rolled back to $release"
