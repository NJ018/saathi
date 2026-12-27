#!/usr/bin/env bash
# What this host is running and whether it is healthy (docs/DEPLOYMENT.md#operations-scripts). Read-only.
#
#   deploy/ops/status.sh
source "$(dirname "$0")/lib.sh"

step "Release"
note "current: $(recorded current-release)   previous: $(recorded previous-release)"
note "last backup: $(recorded last-backup)"

step "Containers"
"${COMPOSE[@]}" ps --format 'table {{.Service}}\t{{.Status}}\t{{.Image}}'
for service in backend web; do
  container="$("${COMPOSE[@]}" ps -q "$service" 2>/dev/null)"
  [[ -n "$container" ]] && note "$service restarts: $(docker inspect --format '{{.RestartCount}}' "$container")"
done

step "Readiness"
if backend_ready; then note "ready"; else note "NOT READY: deploy/ops/logs.sh --alerts"; fi

step "Schema and ledger"
note "schema revision: $(database_revision 2>/dev/null || echo unknown)"
backend_run python -m app.accounts ledger check 2>&1 | sed 's/^/   /' || true

step "Host"
df -h "$DEPLOY_DIR" | awk 'NR == 2 {print "   disk: " $5 " used, " $4 " free"}'
command -v free > /dev/null && free -m | awk '/^Mem:/ {print "   memory: " $3 " MB used of " $2 " MB"}'
docker stats --no-stream --format '   {{.Name}}: cpu {{.CPUPerc}}, memory {{.MemUsage}}' 2>/dev/null | grep -E 'saathi|joyside' || true
