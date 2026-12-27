#!/usr/bin/env bash
# Docker Compose for the production project, with the deployed release's images (deploy/state/release.env).
#
#   deploy/ops/compose.sh ps
#   deploy/ops/compose.sh restart backend      # a restart keeps the same release
#   deploy/ops/compose.sh stop                 # SIGTERM; requests in flight finish within 40 s
#
# Never `down --volumes`: it removes Caddy's certificates (the ledger's volume is external and survives).
source "$(dirname "$0")/lib.sh"
for argument in "$@"; do
  [[ "$argument" == "-v" || "$argument" == "--volumes" ]] && die "refusing --volumes on the production project"
done
exec "${COMPOSE[@]}" "$@"
