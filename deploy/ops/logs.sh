#!/usr/bin/env bash
# The containers' logs (docs/DEPLOYMENT.md#monitoring).
#
#   deploy/ops/logs.sh                 # the last hour, both containers
#   deploy/ops/logs.sh --alerts        # only lines that need the operator: CRITICAL and ERROR, refusals, busy
#   deploy/ops/logs.sh --since 24h backend
#
# The backend logs JSON with codes and counts, never messages, diary, mood or saved-detail content, or secrets.
source "$(dirname "$0")/lib.sh"
since=1h alerts=false services=()
while (( $# )); do
  case "$1" in
    --alerts) alerts=true ;;
    --since) since="${2:?--since needs a duration}"; shift ;;
    *) services+=("$1") ;;
  esac
  shift
done
if [[ "$alerts" == true ]]; then
  "${COMPOSE[@]}" logs --no-color --since "$since" ${services[@]+"${services[@]}"} 2>&1 | grep -E "$ALERT_PATTERN" || echo "no alerts since $since"
else
  exec "${COMPOSE[@]}" logs --no-color --since "$since" ${services[@]+"${services[@]}"}
fi
