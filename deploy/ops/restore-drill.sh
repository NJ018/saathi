#!/usr/bin/env bash
# A restore drill on throwaway Docker objects: proves a backup can be restored, and that the restored database
# and ledger reconcile before anything is served (docs/DEPLOYMENT.md#restore-drill). It never touches the
# deployment's database, ledger or containers.
#
#   deploy/ops/restore-drill.sh /var/backups/joyside-ai/joyside-ai-20261228T030000Z
#
# The argument is a backup's prefix (backup.sh writes PREFIX.database.dump.age, PREFIX.ledger.tar.age and
# PREFIX.manifest). Settings:
#   SAATHI_BACKUP_IDENTITY   required: the age private key file that can decrypt the backup
#   SAATHI_DRILL_IMAGE       the backend image to restore with (default: the deployed one). Use the release
#                            the backup's manifest names, or one with the same schema revision.
#   SAATHI_PG_IMAGE, SAATHI_AGE   as in backup.sh
#
# Steps: checksums against the manifest; a new PostgreSQL container and ledger volume on an internal network;
# pg_restore and the ledger unpacked; then `ledger check`, `reconcile --backend-stopped` and `ledger check`
# again, as an operator restoring production would (docs/SETTINGS_PRIVACY.md#restoring-a-backup). Counts only
# are printed. Everything the drill created is removed at the end, whatever happened.
source "$(dirname "$0")/lib.sh"

prefix="${1:?give a backup prefix, such as /var/backups/joyside-ai/joyside-ai-20261228T030000Z}"
identity="$(compose_setting SAATHI_BACKUP_IDENTITY)"
pg_image="$(compose_setting SAATHI_PG_IMAGE postgres:17-alpine)"
image="${SAATHI_DRILL_IMAGE:-$(backend_image)}"
read -r -a age <<< "${SAATHI_AGE:-age}"

[[ -f "$prefix.database.dump.age" && -f "$prefix.ledger.tar.age" && -f "$prefix.manifest" ]] \
  || die "expected $prefix.database.dump.age, .ledger.tar.age and .manifest"
[[ -n "$identity" && -f "$identity" ]] || die "set SAATHI_BACKUP_IDENTITY to the age private key file"
"${age[@]}" --version > /dev/null 2>&1 || die "the age command isn't available"

step "Checking the files against the manifest"
for file in "$prefix.database.dump.age" "$prefix.ledger.tar.age"; do
  expected="$(awk -v name="$(basename "$file")" '$1 == name {print $3}' "$prefix.manifest")"
  actual="$( (sha256sum "$file" 2>/dev/null || shasum -a 256 "$file") | awk '{print $1}')"
  [[ -n "$expected" && "$expected" == "$actual" ]] || die "$(basename "$file") doesn't match its manifest entry"
  note "$(basename "$file") ok"
done
sed -n 's/^\(created\|release\|schema\) /   backup &/p' "$prefix.manifest" | sed 's/   backup \([a-z]*\) /   backup \1: /'

drill="joyside-drill-$(date -u +%H%M%S)-$RANDOM"
password="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
cleanup() {
  docker rm -f "$drill-db" > /dev/null 2>&1 || true
  docker volume rm "$drill-ledger" > /dev/null 2>&1 || true
  docker network rm "$drill" > /dev/null 2>&1 || true
}
trap cleanup EXIT

step "A throwaway database and ledger volume ($drill)"
docker network create --internal "$drill" > /dev/null
docker volume create "$drill-ledger" > /dev/null
docker run -d --name "$drill-db" --network "$drill" -e POSTGRES_USER=drill -e POSTGRES_PASSWORD="$password" \
  -e POSTGRES_DB=saathi "$pg_image" > /dev/null
# Ask over TCP: on its first start the image runs a temporary server for initialisation that listens on its
# socket only, then restarts. Only the real server answers on 127.0.0.1.
for _ in $(seq 1 60); do
  docker exec "$drill-db" pg_isready -h 127.0.0.1 -U drill -d saathi > /dev/null 2>&1 && break
  sleep 1
done
docker exec "$drill-db" pg_isready -h 127.0.0.1 -U drill -d saathi > /dev/null || die "the drill database didn't start"

step "Restoring the database copy"
# Decrypted only inside the throwaway database container, which is removed at the end. A dump of one schema
# recreates that schema, so the new database's empty `public` goes first.
"${age[@]}" -d -i "$identity" < "$prefix.database.dump.age" \
  | docker exec -i "$drill-db" sh -c 'umask 077 && cat > /tmp/database.dump' || die "decrypting the database copy failed"
docker exec "$drill-db" sh -c '
  if pg_restore --list /tmp/database.dump | grep -q "SCHEMA - public"; then
    psql -q -U drill -d saathi -c "DROP SCHEMA public CASCADE" > /dev/null
  fi
  pg_restore --no-owner --no-privileges --exit-on-error -U drill -d saathi /tmp/database.dump
  status=$?; rm -f /tmp/database.dump; exit $status' || die "pg_restore failed"

step "Restoring the ledger copy"
docker run --rm --user 0 -v "$drill-ledger:/ledger" --entrypoint sh "$image" -c \
  'chown 10001:10001 /ledger && chmod 700 /ledger' > /dev/null
"${age[@]}" -d -i "$identity" < "$prefix.ledger.tar.age" \
  | docker run --rm -i --user 10001:10001 -v "$drill-ledger:/var/lib/saathi/ledger" --entrypoint tar "$image" \
      -C /var/lib/saathi/ledger -xf - || die "unpacking the ledger failed"

# The backend image against the drill database only. Development profile: a bound database keeps every
# ledger rule anyway, and nothing here is served.
drill_run() {
  docker run --rm --network "$drill" -v "$drill-ledger:/var/lib/saathi/ledger" \
    -e SAATHI_ENVIRONMENT=development -e DB_AUTO_MIGRATE=false -e ACCOUNT_DELETION_LEDGER_REQUIRE_MOUNT=true \
    -e "DATABASE_URL=postgresql+psycopg://drill:$password@$drill-db:5432/saathi?sslmode=disable" \
    "$image" "$@"
}

step "Schema revision"
restored="$(drill_run python -c "import asyncio
from app.db.migrate import current_revision
print(asyncio.run(current_revision()) or 'none')" | tail -n 1)"
expected="$(image_revision "$image")"
note "restored $restored; the image expects $expected"
[[ "$restored" == "$expected" ]] || note "they differ: restore with the release the manifest names, then migrate forward"

step "The ledger as restored (read-only)"
drill_run python -m app.accounts ledger check && before=ok || before=refused
note "ledger check: $before (refused is expected when the ledger copy is newer than the database copy)"

step "Reconciling, as before reopening a restored deployment"
# 0: every deletion verified; 2: some accounts quarantined (fenced, for review); 3: a deletion still has a step
# to run, such as the sign-in identity, which needs the production Supabase key this drill never has; 1: error.
status=0
drill_run python -m app.accounts reconcile --backend-stopped || status=$?
case "$status" in
  0) note "every deletion the ledger remembers is verified in the restored copy" ;;
  2) note "some accounts are quarantined: a real restore reviews them (python -m app.accounts quarantined)" ;;
  3) note "a deletion still has a step only production can run; a real restore runs reconcile with its own settings" ;;
  *) die "reconcile failed (exit $status): this backup can't be reopened as is" ;;
esac

step "The ledger after reconciling"
drill_run python -m app.accounts ledger check || die "the ledger still doesn't verify after reconciling"

step "What was restored (counts only)"
docker exec "$drill-db" psql -U drill -d saathi -tA -F ' ' -c \
  "SELECT 'accounts', count(*) FROM users UNION ALL SELECT 'conversations', count(*) FROM conversation_threads
   UNION ALL SELECT 'deletion records', count(*) FROM account_deletions" | sed 's/^/   /'

step "Drill passed: the backup restores, and the deletions it must remember are honoured"
