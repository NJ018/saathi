#!/usr/bin/env bash
# Post-deployment smoke checks through Caddy, from outside the containers (docs/DEPLOYMENT.md#releases).
#
#   deploy/ops/smoke.sh https://joyside-ai.example.com
#
# Read-only: it signs nobody in, sends no message and calls no provider. SAATHI_SMOKE_CACERT names a CA file
# for a local test certificate. Exit status: the number of failed checks.
set -uo pipefail

base="${1:?give the site address, such as https://joyside-ai.example.com}"
base="${base%/}"
curl_options=(--silent --show-error --max-time 15)
[[ -n "${SAATHI_SMOKE_CACERT:-}" ]] && curl_options+=(--cacert "$SAATHI_SMOKE_CACERT")
failed=0

check() {
  if [[ "$2" == true ]]; then printf 'PASS  %s\n' "$1"; else printf 'FAIL  %s%s\n' "$1" "${3:+  ($3)}"; failed=$((failed + 1)); fi
}

# Status, content type and a header of one request.
fetch() {
  curl "${curl_options[@]}" --output /dev/null --dump-header - --write-out '' "$base$1" 2>/dev/null | tr -d '\r'
}
status_of() { printf '%s\n' "$1" | awk 'toupper($1) ~ /^HTTP\// {code = $2} END {print code}'; }
header_of() { printf '%s\n' "$1" | awk -v name="$(printf '%s' "$2" | tr 'A-Z' 'a-z')" -F': ' \
  'tolower($1) == name {sub(/^[^:]*: /, ""); value = $0} END {print value}'; }

ready="$(fetch /api/health/ready)"
check "the backend is ready through Caddy" "$([[ "$(status_of "$ready")" == 200 ]] && echo true)" "$(status_of "$ready")"

home="$(fetch /)"
check "the app's page loads" "$([[ "$(status_of "$home")" == 200 && "$(header_of "$home" content-type)" == text/html* ]] && echo true)" \
  "$(status_of "$home")"
check "the page has its Content-Security-Policy" "$([[ "$(header_of "$home" content-security-policy)" == *"default-src 'self'"* ]] && echo true)"
check "the page can't be framed" "$([[ "$(header_of "$home" x-frame-options)" == DENY ]] && echo true)"
if [[ "$base" == https://* && "$base" != https://localhost* ]]; then
  check "HSTS is sent" "$([[ "$(header_of "$home" strict-transport-security)" == *max-age=* ]] && echo true)"
  plain="$(curl "${curl_options[@]}" --output /dev/null --write-out '%{http_code} %{redirect_url}' "http://${base#https://}/" 2>/dev/null)"
  check "plain HTTP redirects to HTTPS" "$([[ "$plain" == 30[18]\ https://* ]] && echo true)" "$plain"
fi

route="$(fetch /chats)"
check "an app route refreshes to the app's page" "$([[ "$(status_of "$route")" == 200 ]] && echo true)" "$(status_of "$route")"

personas="$(fetch /api/personas)"
check "the API answers through /api" "$([[ "$(status_of "$personas")" == 200 && "$(header_of "$personas" content-type)" == application/json* ]] && echo true)"

me="$(fetch /api/auth/me)"
check "a private route needs a session (401, not the app's page)" \
  "$([[ "$(status_of "$me")" == 401 && "$(header_of "$me" content-type)" == application/json* ]] && echo true)" "$(status_of "$me")"
check "API answers are never cached" "$([[ "$(header_of "$me" cache-control)" == *no-store* ]] && echo true)"

missing="$(fetch /api/no-such-route)"
check "an unknown API route is a JSON 404" \
  "$([[ "$(status_of "$missing")" == 404 && "$(header_of "$missing" content-type)" == application/json* ]] && echo true)"

status_page="$(fetch /deletion-status.html)"
check "the deletion status page loads, sending no referrer" \
  "$([[ "$(status_of "$status_page")" == 200 && "$(header_of "$status_page" referrer-policy)" == no-referrer ]] && echo true)"

for page in privacy terms; do
  # An app route falls back to the app's page, so look for the page itself, not just a 200.
  body="$(curl "${curl_options[@]}" "$base/$page.html" 2>/dev/null)"
  check "the $page page loads" "$([[ "$body" == *"data-legal-page=\"$page\""* ]] && echo true)"
done

metrics="$(fetch /api/internal/metrics)"
check "operator metrics aren't reachable from outside" "$([[ "$(status_of "$metrics")" == 404 ]] && echo true)" "$(status_of "$metrics")"

(( failed == 0 )) && printf '\nAll smoke checks passed.\n' || printf '\n%d smoke checks failed.\n' "$failed"
exit "$failed"
