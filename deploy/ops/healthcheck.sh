#!/usr/bin/env bash
# A host check for cron, every 5 minutes (docs/DEPLOYMENT.md#monitoring). Read-only; no provider is called.
#
#   */5 * * * *  /opt/joyside-ai/deploy/ops/healthcheck.sh >> /var/log/joyside-ai-health.log 2>&1
#
# Checks: readiness through Caddy, both containers healthy and not restarting, disk and memory, the TLS
# certificate's expiry, the last backup's age, and alert lines logged since the last run. Settings (deploy/.env):
#   SAATHI_ALERT_COMMAND   run with the problems on its standard input when anything fails, for example
#                          `mail -s "JoySide AI alert" ops@...` or a script that posts to a chat webhook
#   SAATHI_HEARTBEAT_URL   fetched when everything passes (a dead man's switch: the monitoring service alerts
#                          when the pings stop, which also covers this host being down)
#   SAATHI_BACKUP_MAX_HOURS  the oldest acceptable backup (default 26)
source "$(dirname "$0")/lib.sh"

problems=()
problem() { problems+=("$*"); }
domain="$(compose_setting SAATHI_DOMAIN)"
max_hours="$(compose_setting SAATHI_BACKUP_MAX_HOURS 26)"

ready="$(curl --silent --max-time 10 --output /dev/null --write-out '%{http_code}' "https://$domain/api/health/ready" || true)"
[[ "$ready" == 200 ]] || problem "readiness through Caddy answered ${ready:-nothing}"

for service in backend web; do
  container="$("${COMPOSE[@]}" ps -q "$service" 2>/dev/null)"
  if [[ -z "$container" ]]; then problem "$service isn't running"; continue; fi
  health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$container")"
  [[ "$health" == healthy || "$health" == none ]] || problem "$service is $health"
  restarts="$(docker inspect --format '{{.RestartCount}}' "$container")"
  seen="$(recorded "restarts-$service")"
  [[ -n "$seen" && "$restarts" -gt "$seen" ]] && problem "$service restarted ($restarts restarts in all)"
  record "restarts-$service" "$restarts"
done

used="$(df -P "$DEPLOY_DIR" | awk 'NR == 2 {sub("%", "", $5); print $5}')"
(( used < 85 )) || problem "disk ${used}% full"
if [[ -r /proc/meminfo ]]; then
  available="$(awk '/^MemAvailable:/ {print int($2 / 1024)}' /proc/meminfo)"
  (( available > 200 )) || problem "only ${available} MB of memory available"
fi

expiry="$(echo | openssl s_client -servername "$domain" -connect "$domain:443" 2>/dev/null \
  | openssl x509 -noout -enddate 2>/dev/null | sed 's/^notAfter=//')"
if [[ -z "$expiry" ]]; then
  problem "couldn't read the TLS certificate"
else
  expires="$(date -d "$expiry" +%s 2>/dev/null || date -j -f '%b %e %T %Y %Z' "$expiry" +%s 2>/dev/null || echo 0)"
  (( (expires - $(date +%s)) / 86400 >= 14 )) || problem "the TLS certificate expires in under 14 days ($expiry)"
fi

last="$(recorded last-backup)"
if [[ -z "$last" ]]; then
  problem "no backup has finished on this host"
else
  taken="$(date -u -d "$(echo "$last" | sed -E 's/(....)(..)(..)T(..)(..)(..)Z/\1-\2-\3 \4:\5:\6/')" +%s 2>/dev/null \
    || date -u -j -f '%Y%m%dT%H%M%SZ' "$last" +%s 2>/dev/null || echo 0)"
  (( ($(date +%s) - taken) / 3600 < max_hours )) || problem "the last backup ($last) is older than $max_hours hours"
fi

since="$(recorded last-healthcheck)"
alerts="$("${COMPOSE[@]}" logs --no-color --since "${since:-10m}" backend 2>/dev/null | grep -cE "$ALERT_PATTERN" || true)"
(( alerts == 0 )) || problem "$alerts alert lines in the backend's log since ${since:-10m ago} (deploy/ops/logs.sh --alerts)"
record last-healthcheck "$(date -u +%Y-%m-%dT%H:%M:%SZ)"

stamp="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
if (( ${#problems[@]} )); then
  printf '%s PROBLEMS\n' "$stamp"; printf '  %s\n' "${problems[@]}"
  alert="$(compose_setting SAATHI_ALERT_COMMAND)"
  [[ -n "$alert" ]] && printf 'JoySide AI on %s:\n%s\n' "$domain" "$(printf -- '- %s\n' "${problems[@]}")" | bash -c "$alert"
  exit 1
fi
printf '%s ok\n' "$stamp"
heartbeat="$(compose_setting SAATHI_HEARTBEAT_URL)"
[[ -n "$heartbeat" ]] && curl --silent --max-time 10 --output /dev/null "$heartbeat" || true
