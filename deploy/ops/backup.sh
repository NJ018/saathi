#!/usr/bin/env bash
# Back up JoySide AI's own data, encrypted, and send it off this host (docs/DEPLOYMENT.md#backups-and-restore).
#
#   deploy/ops/backup.sh             # the database (app tables and checkpoints) and the deletion ledger
#   deploy/ops/backup.sh --caddy     # also Caddy's certificates
#
# Settings (deploy/.env or the environment):
#   SAATHI_BACKUP_RECIPIENT   required: the `age` public key (age1...) backups are encrypted to. The private key
#                             stays off this host, with whoever may restore. Nothing is written unencrypted.
#   SAATHI_BACKUP_DIR         where encrypted files are kept on this host (default /var/backups/joyside-ai)
#   SAATHI_BACKUP_KEEP_DAYS   local copies older than this are removed (default 7)
#   SAATHI_BACKUP_UPLOAD      a command run for each finished file, with {} replaced by its path (or the path
#                             added at the end), to copy it off this host, for example:
#                             rclone copy --immutable {} remote:joyside-ai-backups  (its own retention applies there)
#   SAATHI_PG_IMAGE           the PostgreSQL client image (default postgres:17-alpine; at least the server's version)
#   SAATHI_DB_NETWORK         a Docker network the database is reached through (only for the test stack)
#   SAATHI_AGE                the age command (default: age)
#
# The database copy holds personal data, so ACCOUNT_DELETION_BACKUP_DAYS must be at least the longest time any
# copy is kept, here and off this host (docs/SETTINGS_PRIVACY.md#account-deletion).
source "$(dirname "$0")/lib.sh"

with_caddy=false
[[ "${1:-}" == "--caddy" ]] && with_caddy=true

recipient="$(compose_setting SAATHI_BACKUP_RECIPIENT)"
directory="$(compose_setting SAATHI_BACKUP_DIR /var/backups/joyside-ai)"
keep_days="$(compose_setting SAATHI_BACKUP_KEEP_DAYS 7)"
upload="$(compose_setting SAATHI_BACKUP_UPLOAD)"
pg_image="$(compose_setting SAATHI_PG_IMAGE postgres:17-alpine)"
db_network="$(compose_setting SAATHI_DB_NETWORK)"
read -r -a age <<< "${SAATHI_AGE:-age}"

[[ "$recipient" == age1* ]] || die "set SAATHI_BACKUP_RECIPIENT to an age public key (age1...); backups are never written unencrypted"
"${age[@]}" --version > /dev/null 2>&1 || die "the age command isn't available (on Ubuntu: sudo apt install age)"
[[ "$keep_days" =~ ^[0-9]+$ ]] || die "SAATHI_BACKUP_KEEP_DAYS must be a number of days"
[[ -f "$ENV_FILE" ]] || die "no settings file at $ENV_FILE"

umask 077
mkdir -p "$directory"
chmod 700 "$directory"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
prefix="$directory/joyside-ai-$stamp"
finished=()

# copy TARGET COMMAND...: COMMAND's output goes straight into age. The file is kept only if both succeed.
copy() {
  local target="$1"; shift
  if "$@" | "${age[@]}" -r "$recipient" > "$target.partial"; then
    mv "$target.partial" "$target"
    finished+=("$target")
  else
    rm -f "$target.partial"
    return 1
  fi
}
# Only the database address is handed to the client container, in a file only this user can read.
database_env="$(mktemp "${TMPDIR:-/tmp}/joyside-ai-backup.XXXXXX")"
trap 'rm -f "$prefix".*.partial "$database_env"' EXIT
grep -E '^DATABASE_URL=' "$ENV_FILE" > "$database_env" || die "DATABASE_URL isn't set in $ENV_FILE"

step "The database: app tables and checkpoints (schema public), as a pg_dump archive"
ca_file="$(compose_setting SAATHI_DATABASE_CA_FILE "$DEPLOY_DIR/secrets/database-ca.crt")"
[[ "$ca_file" == /* ]] || ca_file="$DEPLOY_DIR/${ca_file#./}"
dump_args=(--rm -i --env-file "$database_env")
[[ -f "$ca_file" ]] && dump_args+=(-v "$ca_file:/run/secrets/database-ca.crt:ro")
[[ -n "$db_network" ]] && dump_args+=(--network "$db_network")
# The URL stays inside the container (from the settings file); only its scheme is changed there for libpq.
copy "$prefix.database.dump.age" docker run "${dump_args[@]}" --entrypoint sh "$pg_image" -c \
  'exec pg_dump --format=custom --compress=6 --no-owner --no-privileges --schema=public \
     "$(printf %s "$DATABASE_URL" | sed "s#^postgresql+psycopg://#postgresql://#")"' \
  || die "the database copy failed; nothing was kept from it"

step "The deletion ledger (its own volume, outside the database's backups)"
copy "$prefix.ledger.tar.age" docker run --rm --user 10001:10001 -v "$(ledger_volume):/ledger:ro" \
  --entrypoint tar "$(backend_image)" -C /ledger -cf - . || die "the ledger copy failed"

if [[ "$with_caddy" == true ]]; then
  step "Caddy's certificates"
  project="$(sed -n 's/^name: *//p' "$COMPOSE_FILE" | head -n 1)"
  copy "$prefix.caddy.tar.age" docker run --rm --user 0 -v "${project}_caddy_data:/data:ro" \
    --entrypoint tar "$(backend_image)" -C /data -cf - . || die "the Caddy copy failed"
fi

# A manifest: what was copied, how big, its checksum and the schema revision. No secret and no content.
revision="$(database_revision 2>/dev/null || echo unknown)"
{
  printf 'created %s\nrelease %s\nschema %s\n' "$stamp" "$(recorded current-release)" "$revision"
  for file in "${finished[@]}"; do
    printf '%s %s %s\n' "$(basename "$file")" "$(wc -c < "$file" | tr -d ' ')" \
      "$( (sha256sum "$file" 2>/dev/null || shasum -a 256 "$file") | awk '{print $1}')"
  done
} > "$prefix.manifest"
finished+=("$prefix.manifest")
for file in "${finished[@]}"; do note "$(basename "$file")"; done

if [[ -n "$upload" ]]; then
  step "Copying off this host"
  read -r -a upload_command <<< "$upload"
  for file in "${finished[@]}"; do
    arguments=() placed=false
    for part in "${upload_command[@]}"; do
      if [[ "$part" == "{}" ]]; then arguments+=("$file"); placed=true; else arguments+=("$part"); fi
    done
    [[ "$placed" == true ]] || arguments+=("$file")
    "${arguments[@]}" || die "the off-host copy of $(basename "$file") failed; the local copy is kept"
  done
else
  note "SAATHI_BACKUP_UPLOAD isn't set: these copies are only on this host, which isn't disaster recovery"
fi

step "Removing this host's copies older than $keep_days days"
find "$directory" -maxdepth 1 -type f -name 'joyside-ai-*' -mtime "+$keep_days" -print -delete | sed 's#^#   removed #'

record last-backup "$stamp"
step "Backup $stamp finished"
