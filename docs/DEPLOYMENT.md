# Deployment

How JoySide AI is built, configured, started and kept safe in production. Status: **implemented and tested**, on `main` since `73d552f` through [pull request #14](https://github.com/NJ018/saathi/pull/14). CI on `main`, [run 52086567346](https://github.com/NJ018/saathi/actions/runs/52086567346), passed all five jobs, the two new ones included. Nothing has been deployed. No live Supabase, Groq or ElevenLabs service, DNS record or public certificate has been used. Real sign-in emails, the Supabase admin API, Supabase's TLS certificates and a real host are still unverified ([remaining blockers](#remaining-blockers)).

## Approved decisions

Approved by the project owner on 27 December 2026 ("Saathi Production Infrastructure — Phase A Approval"), with amendments:

1. Migration `0012_deployment_ledger`: the database's binding to its deletion ledger and the ledger watermark ([schema](#migration-0012)).
2. Ledger format v2: a header, a hash chain and the commands `ledger init`, `ledger bind`, `ledger check` and `ledger adopt`.
3. The `SAATHI_ENVIRONMENT` profile (`development`, `staging`, `production`) and its startup validation.
4. Self-hosted fonts from `@fontsource-variable/dm-sans` and `@fontsource-variable/lora` (SIL Open Font License 1.1).
5. Removing the unused `langchain-google-genai`, relocking with `uv.lock` as the only lock, and installing from hash-pinned exports of it.
6. Two more CI jobs, PostgreSQL Smoke and Containers. The existing three, and their names, stay.
7. Docker Desktop on the development machine, with only `saathi-prodtest` objects, and no pruning.
8. `/health/live` and `/health/ready`, with `/health` kept.

Also required by the approval:
- two containers (Caddy with the built frontend, and the backend), with Supabase and Groq managed elsewhere;
- one Uvicorn worker;
- base images and tools pinned by digest or exact version;
- no Redis, Kubernetes, microservices or self-hosted Supabase;
- the deletion ledger on an explicitly provisioned volume that Compose never creates;
- scripted providers kept out of the production image;
- no commit, push, merge or deploy without approval.

Choices made during implementation, within that scope:
- **The test stack runs the production backend image unchanged.** The scripted Groq is a separate container on the stack's internal network ([local container testing](#local-container-testing)), so no test code is in or added to any image. The approval allowed a separate test image; this needs none.
- **One build tool is pinned beside the lock.** `chess` 1.11.2, which `uv.lock` pins, is published only as source. `backend/requirements-build.txt` pins the `setuptools` that builds it, by hash, so no unpinned tool is downloaded for it ([Python dependencies](#python-dependencies)).
- **Three more production refusals** came out of the review:
  - a database connection whose certificate isn't verified;
  - a changed Groq endpoint;
  - LangSmith or LangChain tracing, which would send users' messages to another service. This one applies in staging too.

## Architecture

```
Internet ──443/80──▶ web (Caddy 2.11.9 + the built React app)      networks: edge, app
                         │  /api, /api/*  → prefix removed, proxied
                         ▼
                     backend (FastAPI, LangGraph, deletion worker,  networks: app (internal), egress
                              Stockfish 19, one Uvicorn worker)
                         │                       │
                         ▼                       ▼
                 Supabase (Auth, PostgreSQL)   Groq          (managed services, over TLS)

Volumes: caddy_data (certificates), caddy_config, ledger (external: the deletion ledger)
```

- **web** terminates HTTPS (certificates from Let's Encrypt or ZeroSSL through Caddy), serves the static build and forwards `/api` to the backend. It is the only container with published ports.
- **backend** has no published port. It reaches the internet only through the `egress` network, which nothing else joins. The `app` network between the two is `internal` (no internet) and has a fixed subnet, so the backend trusts forwarded client addresses from Caddy's fixed address only.
- **PostgreSQL** holds app data and LangGraph checkpoints. It is Supabase's, not a container here. The test stack adds a disposable PostgreSQL that production doesn't use.
- **One backend process.** Request limits and the one-turn-per-thread guard are kept in memory. More workers or hosts need those moved to the database first.
- **Files:** [deploy/compose.yaml](../deploy/compose.yaml) (production), [deploy/compose.test.yaml](../deploy/compose.test.yaml) (the isolated test stack).
- **Hardening.** Every container runs as an unprivileged user with:
  - a read-only root filesystem and a small `/tmp`;
  - all capabilities dropped, and `no-new-privileges`;
  - memory, CPU and process limits.

  Caddy binds 80 and 443 through its own network namespace's `ip_unprivileged_port_start`, not a capability. Logs rotate at 5 × 10 MB.

## Images

| Image | Built from | Base (pinned by digest) | User | Measured size |
| --- | --- | --- | --- | --- |
| backend | [deploy/backend.Dockerfile](../deploy/backend.Dockerfile) | `python:3.13.18-slim-trixie` | `saathi` (10001) | 605 MB (arm64), 378 MB (amd64) |
| web | [deploy/web.Dockerfile](../deploy/web.Dockerfile) | `node:24.24.0-trixie-slim` (build stage), `caddy:2.11.9-alpine` | `caddy-web` (10002) | 107 MB (arm64), 76 MB (amd64) |

Sizes are as Docker reports them on 27 December 2026: arm64 on the development machine (Docker Desktop counts unpacked layers), amd64 in CI. Python packages take 168 MB of the backend; the rest is the Python base and Stockfish 19 with its network.

- **Backend.**
  - Its packages are exactly `requirements.txt`, every file checked against its hash. They are wheels only, except `chess`, which is built from source with the pinned `setuptools`, and the build tool is then removed.
  - Stockfish 19 comes from the repository's installer, which checks the published SHA-256. Its licence files travel with it.
  - Only `backend/app` is copied in. There's no environment file, database, test or development tool.
  - It runs `uvicorn app.main:app --workers 1 --proxy-headers --timeout-graceful-shutdown 30 --no-access-log --no-server-header`.
  - The image sets `SAATHI_ENVIRONMENT=production`, `DB_AUTO_MIGRATE=false`, the ledger path `/var/lib/saathi/ledger/deletions.log`, `ACCOUNT_DELETION_LEDGER_REQUIRE_MOUNT=true` and `CHESS_ENGINE_PATH=/opt/stockfish/stockfish`.
  - The healthcheck is `/health/ready`.
- **Web.**
  - `npm ci` uses the lockfile, with install scripts off.
  - The build sets `VITE_API_URL=/api` and `VITE_VOICE_LOUNGE_ENABLED=false`. It fails if the bundle contains a credential-like string (a Groq key, a Supabase secret key or `service_role`).
  - The healthcheck is Caddy's admin endpoint, which listens on the container's loopback only.
- **[.dockerignore](../.dockerignore)** admits named paths only, so `.env` files, databases, backups, `node_modules` and `.venv` never reach a build.

Build from the repository root with `docker compose -f deploy/compose.yaml build`.

## Configuration

Two files on the server, in `deploy/`, neither committed (`.gitignore` covers them, and `deploy/secrets/`):

- **`deploy/.env`**: Compose's own settings, copied from [compose.env.example](../deploy/compose.env.example). These are the domain, the ACME email, the ledger volume's name, the database CA file, and the internal subnet with Caddy's fixed address on it. There are no secrets in it.
- **`deploy/production.env`**: the backend's settings and secrets, copied from [production.env.example](../deploy/production.env.example), then `chmod 600`. Settings it doesn't list keep the defaults in [config.py](../backend/app/config.py).

| Variable | Production value | Why |
| --- | --- | --- |
| `SAATHI_ENVIRONMENT` | `production` (set by the image) | Turns on the startup refusals below and ledger protection |
| `DATABASE_URL` | `postgresql+psycopg://…:5432/postgres?sslmode=verify-full&sslrootcert=/run/secrets/database-ca.crt` | App data and checkpoints. [Database connection](#database-connection) |
| `DB_AUTO_MIGRATE` | `false` | Schemas change only through the migration step |
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` | The project's | Email sign-in codes |
| `SUPABASE_SECRET_KEY` | The project's secret key | Backend only, only for deleting a deleted account's identity |
| `GROQ_API_KEY` | The account's key | Chat, safety checks, voice notes |
| `CORS_ORIGINS` | `["https://<domain>"]` | Writes from any other origin are refused |
| `AUTH_COOKIE_SECURE` | `true` | `__Host-saathi_session`: Secure, HttpOnly, SameSite=Lax, Path=/ |
| `METRICS_TOKEN` | A long random value, or empty | `GET /internal/metrics` from inside the host only |
| `USAGE_DAILY_*`, `USAGE_GLOBAL_DAILY_*` | Budgets for this deployment | Reserved before every provider call |
| `ACCOUNT_DELETION_LEDGER_PATH` | `/var/lib/saathi/ledger/deletions.log` (set by the image) | [The deletion ledger](#the-deletion-ledger) |
| `ACCOUNT_DELETION_BACKUP_DAYS`, `ACCOUNT_DELETION_MARGIN_DAYS` | The confirmed backup horizon, and 14 | 0 days keeps deletion unavailable |
| Trusted proxy | `FORWARDED_ALLOW_IPS` = Caddy's fixed address (set by Compose) | Uvicorn reads forwarded addresses from Caddy only |
| `TTS_ENABLED`, `VOICE_LOUNGE_ENABLED` | `false` | Deferred. Production refuses `true`. The frontend build sets `VITE_VOICE_LOUNGE_ENABLED=false` |

**Startup refusals.** `staging` and `production` refuse to start, before touching the database, with codes only and no values ([app/deployment.py](../backend/app/deployment.py)):
- `database_not_postgresql`;
- `auth_cookie_not_secure`;
- `cors_origins_empty`, `cors_origin_not_https`, and `cors_origin_local` (production only);
- `db_auto_migrate_on`;
- `tts_enabled`, `voice_lounge_enabled`;
- `tracing_enabled`: `LANGSMITH_TRACING`, `LANGSMITH_TRACING_V2`, `LANGCHAIN_TRACING` or `LANGCHAIN_TRACING_V2` on.

Production also refuses two more:
- `database_tls_not_verified`: `sslmode` other than `verify-full` or `verify-ca`.
- `groq_endpoint_changed`: `GROQ_API_BASE` or `GROQ_BASE_URL` set. Only the test stack sets them, for its scripted Groq.

Staging allows `https://localhost` origins and an unencrypted database connection, for the isolated test stack.

## Database connection

- **TLS, verified.** Download the certificate authority file from the Supabase dashboard (Database settings, SSL configuration). Put it at `deploy/secrets/database-ca.crt`, or wherever `SAATHI_DATABASE_CA_FILE` points. Compose mounts it read-only at `/run/secrets/database-ca.crt`. `sslmode=verify-full` checks the chain and the host name. The same URL reaches both SQLAlchemy (psycopg 3) and LangGraph's PostgreSQL saver, which uses it as a libpq connection string.
- **Which endpoint.** Use the direct connection (if the host has IPv6) or Supavisor's **session** pooler on port 5432. Don't use the transaction pooler (port 6543): SQLAlchemy's psycopg driver prepares statements after five uses, and the deletion fence relies on transaction-scoped locks held across statements. LangGraph's saver already disables prepared statements (`prepare_threshold=0`).
- **Unverified live.** Whether Supabase's session pooler presents a certificate that verifies against the dashboard's CA file with `verify-full` hasn't been tried. If it doesn't, use the direct connection; don't lower `sslmode`. Production refuses anything below `verify-ca`.
- **Connections.** One backend uses at most SQLAlchemy's pool (5, plus 10 overflow), plus 1 for the checkpoint saver, plus 1 or 2 for the migration and operator commands.

## Migrations

`DB_AUTO_MIGRATE=false` in production. Startup refuses a schema that isn't at the latest revision (`ensure_schema_current`). In staging and production, it also refuses checkpoint tables that aren't at LangGraph's latest migration, without creating them (`open_saver(setup=False)`, `CheckpointSchemaError`).

`python -m app.db.migrate` is the only step that changes a schema. It upgrades the app's tables to the latest revision, then creates or upgrades LangGraph's checkpoint tables. Nothing else at startup changes a schema. LangGraph's own setup runs only in development and in this step.

### Upgrading

1. **Back up.**
   - Take a Supabase backup, or note the point-in-time recovery position.
   - Copy the ledger volume ([backups](#backups-and-restore)).
2. **Stop the old backend:** `docker compose stop backend`. Caddy answers 502 for the API meanwhile.
3. **Migrate** with the new image: `docker compose run --rm backend python -m app.db.migrate`. It prints the revision and "Checkpoint schema is ready."
4. **Start:** `docker compose up -d`. The backend turns healthy once `/health/ready` passes, and Caddy starts after it.
5. **Check:**
   - `docker compose ps` shows both containers healthy;
   - `curl -fsS https://<domain>/api/health/ready` passes;
   - `docker compose run --rm backend python -m app.accounts ledger check` reports ok.

**Rollback limits.** Rolling back the image is safe only while the schema hasn't changed: startup refuses a schema at any revision but the image's own. So rolling back across a migration means one of these:
- Restoring the database backup, then [reconciling](#backups-and-restore).
- A reviewed downgrade. `0012` refuses to downgrade while the database is bound to a ledger, and `0011` refuses while any deletion record exists.

Never delete the `deployment_ledger` row to make a downgrade pass. The ledger volume is never rolled back with the image.

### Migration 0012

One new table. No existing table changes and nothing is backfilled.

`deployment_ledger`: the one deletion ledger this database belongs to, and the last point of that ledger the database has recorded.

| Column | Type | Rule |
| --- | --- | --- |
| `id` | `SMALLINT` | Primary key, `CHECK (id = 1)`: at most one row (a singleton) |
| `deployment_id` | `VARCHAR(64)` | Not null, `CHECK (length(deployment_id) > 0)`. The name the operator gave the deployment at `ledger init` |
| `ledger_id` | `VARCHAR(36)` | Not null. The UUID in the ledger's header |
| `ledger_path` | `VARCHAR(1024)` | Not null. Where the ledger was initialised, used when `ACCOUNT_DELETION_LEDGER_PATH` is unset |
| `requires_mount` | `BOOLEAN` | Not null. Whether the ledger must be on a mounted volume, set at `ledger init` and never lowered |
| `head_seq` | `BIGINT` | Not null, default 0, `CHECK (head_seq >= 0)`. The ledger's last sequence number this database has recorded |
| `head_hash` | `VARCHAR(64)` | Not null. The hash of that line, or of the header's anchor when `head_seq` is the anchor's |
| `bound_at` | `TIMESTAMP WITH TIME ZONE` | Not null |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | Not null |

- **Upgrade.** Creates the table. Idempotent on SQLite, where DDL runs outside the transaction: an existing table must have exactly these columns and constraints, or the upgrade stops, as `0010` and `0011` do.
- **Downgrade.** Refused while the row exists: removing it would remove the protection that makes a missing or older ledger stop the backend. With no row, it drops the table. `0011`'s downgrade still refuses while any deletion record exists.
- **Writes.** Only `ledger init`, `ledger bind` and `ledger adopt` insert the row, and only when none exists. The watermark advances with one conditional `UPDATE … WHERE id = 1 AND ledger_id = :ledger AND head_seq = :old_seq AND head_hash = :old_hash`, only to a later sequence that the ledger shows follows the old one, so concurrent writers can't move it backwards or onto an unrelated hash. Nothing in the application deletes the row.
- **Tested.** Fresh SQLite and PostgreSQL installs, an upgrade from a populated `0011` database, the singleton and its other rules, an interrupted upgrade, and the refused downgrade: [test_deployment_ledger_migration.py](../backend/tests/test_deployment_ledger_migration.py) and [smoke_postgres_ledger.py](../backend/tests/smoke_postgres_ledger.py). It was applied in the container test to a disposable PostgreSQL 18.7, and never to the owner's databases.

## The deletion ledger

The ledger records account deletions outside the database's backup and restore boundary, so that a restored database can't quietly bring a deleted account back. This phase fixes the audit's findings C1 and C2:
- **C1:** an unreadable or corrupt ledger was logged and the backend started anyway.
- **C2:** a missing ledger was silently created empty.

The deletion stages themselves are described in [SETTINGS_PRIVACY.md](SETTINGS_PRIVACY.md#deletion-ledger).

### Format v2

Source: [services/deletion_ledger.py](../backend/app/services/deletion_ledger.py).

- **Header.** The first line is `{"v":2,"type":"header","ledger":<uuid>,"deployment":<name>,"created":…,"base":{"seq","hash"}}`.
- **Events.** Each event line is `{"v":2,"type":"event","seq","prev","event","deletion","account","at","status"}`. `prev` is the SHA-256 of the previous line. The first event follows `base` (a genesis hash derived from the ledger's ID, or the last line a compaction dropped).
- **Checksums.** Every line ends with a tab and a 16-character checksum of itself.
- **What it holds.** No line holds an email, a message or anything an account wrote. `status` is the SHA-256 of the status token.
- **Marker.** `.saathi-ledger`, beside the file, names the same ledger and deployment, with its own checksum.
- **What the chain can prove.** It detects a changed, reordered, removed or truncated line, and another deployment's ledger. It doesn't prove the history is complete: anyone who can write the file can write a new, consistent one. The database binding and the ledger's independent backups are what make a replaced or rolled-back ledger detectable ([residual risks](#security-assumptions-and-residual-risks)).

### When a deployment is protected

A deployment is protected if any of these anchors holds:
1. the database has a `deployment_ledger` row;
2. `SAATHI_ENVIRONMENT` is `staging` or `production`;
3. the database has any `account_deletions` row.

Anchor 1 lives in the database, so changing the environment can't remove it. Removing the ledger path, switching deletion off, removing the Supabase key or setting `SAATHI_ENVIRONMENT=development` doesn't remove it either. Neither does turning off the mount requirement: `requires_mount` is kept in the binding and is never lowered. All of these were tried, offline and in the container.

A protected deployment's backend refuses to start until the ledger is verified ([ledger_guard.py](../backend/app/services/ledger_guard.py)). A missing ledger is never created by startup.

### Startup checks

In order, each with a short reason code:

1. **The binding.** It must exist (`ledger_not_initialised` or `ledger_unbound` otherwise). The configured path must match the binding's (`ledger_path_changed`).
2. **The place.**
   - An absolute path whose folder isn't reached through a link (`ledger_path_unsafe`).
   - The folder owned by the backend's user and not writable by group or others (`ledger_permissions`).
   - The folder a mount point when required (`volume_not_mounted`).
   - The marker present and naming this ledger (`marker_mismatch`).
   - The file present (`ledger_missing`), regular, mode 0600 and owned by the backend's user (`ledger_permissions`).
   - A marker alone isn't taken as proof: the mount, the ownership, the binding's ledger ID and the chain are checked too.
3. **The chain.** Every line parses, every checksum and `prev` link holds, and the header matches the binding's ledger and deployment. Failures are `ledger_corrupt`, `ledger_header` and `ledger_wrong_deployment`.
4. **The watermark.** The line at the database's `head_seq` must exist and have the recorded hash. Failures are `ledger_truncated` (an older copy of the ledger), `ledger_diverged` and `database_older_than_ledger` (compacted past the database's watermark).
5. **The restored database.** The ledger must have no accepted or completed deletion within retention that the database doesn't know about (`database_behind_ledger`, with the count and the reconcile command).

The refusal message names the code and the command that explains it. Paths, IDs and account details stay out of the message and the logs.

### While serving

- **Periodic checks.** Every `LEDGER_CHECK_SECONDS` (15 by default), a task rechecks the place, the binding and whatever was appended since the last check. It reads only the new bytes, and compares the file's device, inode and size. It never scans the whole file again.
- **On failure.** A failure is sticky until restart. It logs CRITICAL `deletion_ledger_refused` with the code, readiness fails, and `IntegrityGateMiddleware` answers every request 503 (`service_unavailable`), except `/health`, `/health/live` and `/health/ready`. So private data stops being served, not just reported as unready. The deletion worker stops claiming work.
- **What counts as a failure.** A file replaced, truncated, removed, made unreadable or loosened in permissions; the marker changed; the binding removed or changed; the database's watermark moving backwards (`database_watermark_regressed`: the database was restored under a running backend); or a corrupt append.
- **Bounded reads.** A database error during a recheck is logged and retried at the next interval, and isn't taken as ledger damage. Readiness waits at most 2 seconds for a fresh check.

### Watermark and durability

- **Appends.**
  - Each append takes an exclusive `flock` on `<path>.lock`.
  - It reads the tail, writes one line with `write`, then calls `fsync`.
  - It never creates the file (`O_CREAT` is never used).
  - A deletion stage is reported accepted or completed only after its line is durable.
- **The watermark** follows the durable appends.
  - It moves by a compare-and-set on `(head_seq, head_hash)`, up to 3 attempts. It moves only forward, and only to a line whose chain the ledger shows follows the current watermark.
  - A process with an older view never moves it back.
  - An unrelated hash at the same sequence fails `ledger_diverged`.
  - A crash between an append and the watermark update leaves the watermark behind. That's normal: it's caught up at the next start or recheck.
  - Concurrent advances from eight processes were tested on SQLite and on PostgreSQL's row locks.
- **Torn final line.**
  - After the watermark (provably uncommitted: the database never recorded it), it is cut off before the next append.
  - At or before the watermark (a line the database recorded is damaged or missing), it is `ledger_truncated`, and the backend stops.
  - A complete line that lacks only its newline is kept, and terminated before the next append.
- **Compaction** (the hourly prune):
  - It never removes a line after the database's watermark, or newer than the backup horizon plus margin. The watermark's own line may become the new anchor, whose hash the header keeps, so the watermark still verifies.
  - It keeps every line it keeps byte for byte, with its `seq` and hash.
  - The new header's `base` is the last line dropped, so the chain stays verifiable from the watermark.
  - Deletions still within retention, and unresolved intents, are carried forward as `carry` events before older lines go.
  - It writes a full copy, verifies it, `fsync`s it, `rename`s it over the ledger and `fsync`s the folder. An interrupted compaction leaves the old ledger whole (tested with a crash and a full disk).

### Failure orderings

These complement the [failure matrix](SETTINGS_PRIVACY.md#failure-matrix). All are tested offline unless marked.

| When | What fails | Result |
| --- | --- | --- |
| Append | The process dies before `fsync` | The line may be torn. After the watermark it's uncommitted, and cut at the next append. The stage it would have recorded wasn't reported, and the worker writes it again |
| Between append and watermark | The process dies | The watermark is behind; caught up at the next start or recheck |
| Watermark update | Another process moved it first | The compare-and-set fails; re-read and retried, never moved back |
| Watermark update | The database is down | Logged, retried at the next recheck. The ledger is already durable |
| Startup | The ledger is missing, unreadable, corrupt, older, another deployment's or unmounted | Refused, with the code (tested in the container for: no volume, an empty volume, a changed line) |
| Startup | The database was restored | Refused with `database_behind_ledger` until reconciled (tested on PostgreSQL with a real `pg_dump` and restore) |
| Serving | The ledger fails a recheck | Every request but health gets 503; readiness fails (tested in the container) |
| Compaction | Crash or full disk | The old ledger stays whole |
| `adopt` | Crash or failure mid-way | The original v1 file stays in place, with its backup beside it; retry works |

### Operator commands

Run with the backend's image and environment, with every backend stopped where shown. They read only the database and the ledger, and print codes and counts, never account details.

| Command | What it does | Refuses |
| --- | --- | --- |
| `python -m app.accounts ledger init --deployment NAME --backend-stopped` | Creates the marker (`O_EXCL`) and a new ledger, then binds this database to it | An existing ledger or marker, a bound database, a database with unresolved deletions, an unmounted volume in staging or production |
| `python -m app.accounts ledger check` | Verifies the binding, place, chain, watermark and database, read-only. Exit 0 when ok | Nothing: it reports |
| `python -m app.accounts ledger bind --backend-stopped [--path P]` | Binds an unbound database to an existing ledger, at its last whole line. On a bound database, moves the ledger to a new path (same ledger ID, verified chain) | A different ledger ID, a database behind the ledger (reconcile first), any reset of the watermark |
| `python -m app.accounts ledger adopt --deployment NAME --backend-stopped` | Converts a format v1 ledger to v2 and binds it. It backs the original up first as `<name>.v1-backup-<time>-<random>`, keeps every event and open intent, and checks the converted ledger folds to the same states | A bound database, a v2 file. A failed adoption leaves the original in place |
| `python -m app.accounts reconcile --backend-stopped [--ledger COPY]` | After a database restore ([SETTINGS_PRIVACY.md](SETTINGS_PRIVACY.md#restoring-a-backup)), then catches the watermark up | An unusable ledger |

In Compose, prefix each with `docker compose run --rm backend`.

## First deployment

On a host with Docker Engine and Compose v2, the domain's DNS already pointing at it, and ports 80 and 443 open:

```sh
git clone https://github.com/NJ018/saathi.git && cd saathi/deploy
cp compose.env.example .env                    # set SAATHI_DOMAIN and SAATHI_ACME_EMAIL
cp production.env.example production.env && chmod 600 production.env   # fill in every placeholder
mkdir -p secrets && cp /path/to/supabase-ca.crt secrets/database-ca.crt
docker volume create saathi-deletion-ledger     # once; Compose never creates it
docker compose build
docker compose run --rm backend python -m app.db.migrate
docker compose run --rm backend python -m app.accounts ledger init --deployment saathi-production --backend-stopped
docker compose run --rm backend python -m app.accounts ledger check
docker compose up -d
docker compose ps                               # both healthy
curl -fsS https://<domain>/api/health/ready
```

What happens when something is missing:
- `docker compose up` refuses to start without the external volume.
- A backend started without the volume mounted refuses with `volume_not_mounted`.
- With an empty replacement volume, it refuses with `ledger_missing` or `marker_mismatch`, because the database stays bound to the original ledger.

Each of these was tested in the container ([local container testing](#local-container-testing)).

To stop: `docker compose stop` (SIGTERM; requests in flight finish, within 40 s). To start again: `docker compose up -d`. Never use `docker compose down --volumes` on the production project: it would remove Caddy's certificates. The ledger volume is external, so Compose won't remove it.

## Health checks

Source: [api/health.py](../backend/app/api/health.py). Through Caddy the paths start with `/api`.

| Route | Answers | Touches |
| --- | --- | --- |
| `/health`, `/health/live` | 200 `{"ok": true}` while the process runs | Nothing |
| `/health/ready` | 200 `{"status": "ready"}`, or 503 `{"status": "not_ready", "failing": [...]}` | See below |

`/health/ready` checks, each within 2 seconds:
- `database`: one `SELECT` of the revision;
- `schema`: that revision is the latest;
- `checkpoints`: one query on the checkpoint store;
- `ledger`, where the deployment is protected: a fresh recheck;
- `stockfish`, in staging and production: the binary is present and executable, without starting a search.

Probes make no model call, send no email, start no Stockfish search and write nothing. All probes share one result for 2 seconds, so a flood of them uses about one database connection. The response names failing checks only; the reasons are in the logs. All three routes answer `Cache-Control: no-store`, and the integrity gate never blocks them.

## Reverse proxy

Source: [deploy/caddy/](../deploy/caddy/).
- [saathi.caddy](../deploy/caddy/saathi.caddy): routes and headers.
- [Caddyfile](../deploy/caddy/Caddyfile): production.
- [Caddyfile.test](../deploy/caddy/Caddyfile.test): the local test site at `https://localhost:8443`, with a certificate from Caddy's own local authority that nothing is asked to trust, and no HSTS.

**Routes:**
- **`/api` and `/api/*`** go to the backend with the prefix removed. The backend's errors stay JSON: an unknown API path is the backend's 404, never the app's page.
- **Not public:** `/api/internal/*` (metrics), `/api/docs`, `/api/redoc` and `/api/openapi.json` answer a JSON 404 at Caddy. That includes encoded forms such as `/api/%69nternal`.
- **`/assets/*`** are content-hashed build files, `immutable` for a year. A missing one is a 404, never the app's page cached for a year.
- **Everything else** is a file from the build if one exists, else `index.html`, so app routes refresh correctly.
  - `index.html` is `no-cache`.
  - `/images`, `/audio` and `/licenses` are cached for a week.
  - `/deletion-status.html` is served as itself, with `Referrer-Policy: no-referrer` and `no-store`.

**Proxy behaviour:**
- **Forwarded addresses.** Caddy sets `X-Forwarded-For` to the connecting address. With no `trusted_proxies`, it ignores clients' own forwarding headers. Uvicorn accepts forwarded headers only from Caddy's fixed address (`FORWARDED_ALLOW_IPS`). Tested: changing `X-Forwarded-For`, `X-Real-IP` or `Forwarded` on each request doesn't escape the per-address limit. If a CDN is added in front later, list only its published address ranges in Caddy's `trusted_proxies`.
- **Origin and cookies.** Caddy passes the browser's `Origin` and `Host` unchanged. The backend's Origin check compares against `CORS_ORIGINS`, and the `__Host-` cookie is Path=/ and host-only, so it works under `/api` (tested through Caddy).
- **Limits.** Request bodies are capped at 12 MB (the largest request is a 10 MiB voice note; the backend checks its own limits). Read timeouts: headers 10 s, body 120 s, idle 2 min. The upstream response-header timeout is 180 s, longer than a chat turn's bounded provider calls. Static files are compressed (zstd, gzip); API responses aren't, so no response mixes secrets with reflected input under compression.
- **No edge rate limiting.** The standard Caddy build has no rate-limit module. Per-address and per-account limits are the backend's, in its one process. Limits at the edge would need a custom Caddy build (`xcaddy` with a rate-limit plugin) or a CDN or WAF in front, and neither is configured.

## Security headers

**On the app's pages and files**, from Caddy:

```
Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob:;
  media-src 'self' blob:; font-src 'self'; connect-src 'self'; manifest-src 'self'; worker-src 'none';
  object-src 'none'; frame-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self';
  upgrade-insecure-requests
```

There's no `'unsafe-inline'` and no `'unsafe-eval'`, and no third-party source. The build has no inline script or style.

Why each part is there:
- `blob:` is for audio the app plays from memory, and group pictures.
- React's `style` properties are set through the DOM, which CSP allows.
- Fonts are files from the site. The build keeps them out of `data:` URLs (`assetsInlineLimit` in [vite.config.js](../frontend/vite.config.js)).

**Everywhere**, set by Caddy only where the backend didn't set its own:
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: same-origin`
- `Permissions-Policy: accelerometer=(), browsing-topics=(), camera=(), display-capture=(), geolocation=(), gyroscope=(), magnetometer=(), microphone=(self), payment=(), usb=()`
- `Cross-Origin-Opener-Policy: same-origin`

There's no `Server` or `Via` header. Production adds `Strict-Transport-Security: max-age=31536000`. `includeSubDomains` and `preload` stay off until every subdomain serves HTTPS.

**On API responses**, from the backend ([middleware.py](../backend/app/core/middleware.py)):
- `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`
- `nosniff`, `DENY` and `no-referrer`
- Caddy adds `Cache-Control: no-store` to any response the backend didn't mark. The group-picture route keeps its own private caching.

Each header appears once (tested).

**Checked in a real browser** (Chrome, through Caddy, production build):
- no CSP violation on any of the nine screens or the deletion status page;
- fonts load from the site;
- the microphone works (with Chrome's fake device), and so do audio from files and `blob:` URLs, `blob:` pictures, a blob download (Chess PGN) and a chat turn;
- no request goes to another site.

**Fonts.** DM Sans and Lora come from `@fontsource-variable/dm-sans` 6.0.0 and `@fontsource-variable/lora` 6.0.1 (SIL OFL 1.1). They are the same families as before, with variable weights covering every weight used (400–700, including 450, 550 and 650). The Unicode subsets are the ones Google Fonts served:
- DM Sans: Latin and Latin Extended;
- Lora: Latin, Latin Extended, Cyrillic, Vietnamese, math and symbols.

Devanagari falls back to system fonts, as it did before. The licences are served at `/licenses/DM-Sans-OFL.txt` and `/licenses/Lora-OFL.txt`. The deletion status page keeps its system fonts.

## Python dependencies

- **`uv.lock` is the only lock.** `backend/requirements.txt` (runtime) and `backend/requirements-dev.txt` (adds pytest) are its hash-pinned exports:
  ```
  uv export --frozen --no-emit-project [--no-dev] --format requirements-txt -o …
  ```
- **The one source package.** `chess` 1.11.2 is published only as source. [requirements-build.txt](../backend/requirements-build.txt) pins `setuptools` 84.2.1 by hash. Install it first, then the requirements with `--require-hashes --no-build-isolation`. The image and every CI job do this.
- **Removed.** `langchain-google-genai` had no import anywhere. Relocking removed it and its eight transitive packages (`google-genai`, `google-auth`, `cryptography`, `cffi` and others). No other version changed, and the full suite passed on the new lock before any other change.
- **Unused-package audit.** The other declared dependencies are all imported or loaded at runtime.
- **CI checks the lock.** The Containers job checks the lock still satisfies `pyproject.toml` (`uv lock --check`, uv 0.13.7 pinned by digest) and that both exports match it.
- **Architectures.** Every runtime package has a wheel for linux/amd64 and linux/arm64 on CPython 3.13 except `chess`, which is pure Python. The images were built and tested on arm64 locally and on amd64 in CI (the Containers job).

### Dependency audits

Run on 27 December 2026.

| Tool | Result |
| --- | --- |
| `npm audit` (all, and `--omit=dev`) | 0 vulnerabilities |
| `pip-audit -r requirements-dev.txt` | 9 entries in 2 packages, none with a fixed version published |

The two unresolved advisories, unreachable as deployed:
- **`orjson` 3.13.0.** Four advisories: PYSEC-2026-4403, -4404, -4405 and -4406 (GHSA-8w9h-qcf8-jg86, GHSA-gxwc-9pfr-x84p, GHSA-xx49-6mph-j9xm, GHSA-x24x-6cph-g679). They cover key-hash collisions in `loads` and buffer overflows in `dumps`.
  - It comes in through `langgraph-checkpoint-postgres` (declared, not imported), `langgraph-sdk` and `langsmith`.
  - JoySide AI never imports it. FastAPI uses the standard library's `json`. Checkpoints use `ormsgpack`.
  - The packages that do call it, LangGraph's stores, the LangGraph SDK and LangSmith tracing, aren't used. Tracing is now refused in staging and production.
  - Upgrade when a fixed version is published.
- **Pillow 13.0.0.** CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9), a crash in `ImageMath` divide and modulo.
  - JoySide AI doesn't use `ImageMath`, and opens uploads as PNG, JPEG or WebP only.
  - Upgrade when a fixed version is published.

## Local container testing

`bash deploy/tests/run.sh` (add `--keep` to leave the stack running at `https://localhost:8443`). It uses only Docker objects named `saathi-prodtest*` and prunes nothing.

**What the stack is.** [compose.test.yaml](../deploy/compose.test.yaml) runs:
- the production images, unchanged;
- a disposable `postgres:18.7-alpine`;
- [scripted_groq.py](../deploy/tests/scripted_groq.py), a standard-library stand-in for Groq's chat API. It answers the safety check with `OK` and a companion turn with a fixed reply, and logs nothing.

The backend is in `staging` with [test.env](../deploy/test.env), and has no route to the internet: its only network is internal (tested). Supabase isn't configured, so the tests sign in synthetic accounts by adding session rows to the test database, as the repository's browser checks do. The backend has no test-only sign-in path.

**What the runner does:**
1. Starts clean.
2. Builds the images.
3. Creates the ledger volume.
4. Runs `python -m app.db.migrate`, `ledger init` and `ledger check`.
5. Starts the stack.
6. Runs [smoke.py](../deploy/tests/smoke.py) and [browser.mjs](../deploy/tests/browser.mjs). The browser check drives headless Chrome through the DevTools protocol with Node 24's built-in WebSocket, and a throwaway profile.
7. Removes the stack.

The smoke checks cover:
- **Images:** non-root users; no secret, database, JoySide AI test or build tool in them; no credential or third-party font in the bundle; a real Stockfish search inside the image.
- **Routing:** `/`, an app route, the status page, built files, a missing built file, `/api`, `/api/`, unknown API paths and the closed operator routes.
- **Headers:** each security header present once, and HSTS in the production Caddyfile (`caddy adapt`).
- **Sessions:** the `__Host-` cookie through Caddy, and the cookie attributes on sign-out.
- **Origin:** writes refused from another origin and with no Origin.
- **Forwarded addresses:** forged forwarding headers don't escape the per-address limit.
- **Chat and Chess:** a chat turn and its replay; a Chess move by the real engine through the API.
- **Hardening:** a read-only root filesystem, no internet for the backend, only Caddy publishing a port (on loopback).
- **Load:** concurrent chat turns, and resource measurements.
- **Restarts:** a restart keeps sessions and the ledger.
- **Shutdown:** a turn in flight when SIGTERM arrives completes, then a clean stop.
- **Ledger refusals:** no ledger volume, an empty replacement volume, a changed ledger, the production profile with the test stack's settings, and switching to `development` with the ledger settings cleared. Each refuses to start.
- **Runtime damage:** with the ledger's permissions loosened while serving, readiness fails within seconds, private requests get 503 and liveness answers. After the fix and a restart, it serves again.

The browser check covers:
- all nine screens rendering with no CSP violation or script error;
- all eight games on Play Together;
- the fonts, the microphone, audio, pictures, a download and a chat turn;
- the deletion status page and its `no-referrer`;
- no request to another site.

Three full runs on 27 December, the last on the final code, each passed all 88 checks: 66 smoke and 22 browser.

### Measured resources

On a MacBook (Apple silicon, Docker Desktop with Engine 29.8.2, linux/arm64), 27 December 2026:

Ranges are across two full runs (Docker's memory figure includes some page cache, so it varies):

| Container | Idle (20 s after the last request) | During 5 concurrent clients sending chat turns | Limit set |
| --- | --- | --- | --- |
| backend | 344–374 MiB, 1–2% CPU | 346–376 MiB | 1 GiB, 1.5 CPU |
| web (Caddy) | 22–68 MiB, 0% CPU | 22–69 MiB, up to 2% CPU | 256 MiB, 0.5 CPU |
| PostgreSQL (test only) | 43–102 MiB | 49–105 MiB | 512 MiB |

20 chat turns from 5 clients finished in 3.6 s, all 200, but the model was scripted: this measures JoySide AI's own overhead, not Groq's latency. A Stockfish search uses one core for up to 3 s (`CHESS_ENGINE_MOVE_SECONDS`), one at a time by default.

No sustained load test, and no test on the intended host, has been run.

Docker's disk use on this machine grew by 2.6 GB during the work: images +1.15 GB, build cache +1.47 GB.

## Backups and restore

| What | Where | Backup |
| --- | --- | --- |
| App data and checkpoints | Supabase PostgreSQL | Supabase's daily backups or point-in-time recovery (plan-dependent). Confirm the horizon and set `ACCOUNT_DELETION_BACKUP_DAYS` to it |
| Deletion ledger | The `saathi-deletion-ledger` volume | Its own backups: encrypted, access-restricted, kept off this host and away from the database's backups |
| Certificates | `caddy_data` | Optional: Caddy obtains them again (watch the certificate authority's rate limits) |
| Configuration | `deploy/.env`, `deploy/production.env`, `deploy/secrets/` | In the operator's password manager or secret store, not in Git |

**Ledger backups.**
- Copy the volume with the backend running. Appends are single `fsync`ed lines, and a torn final line after the watermark is recognised as uncommitted.
  ```sh
  docker run --rm -v saathi-deletion-ledger:/ledger:ro -v "$PWD":/out alpine \
    tar -C /ledger -czf /out/ledger-$(date -u +%Y%m%dT%H%M%SZ).tgz .
  ```
- Encrypt the archive (for example with `age` or `gpg`), and send it to storage the database's administrators can't also restore over.
- A second copy on the same VM isn't disaster recovery: losing the VM or its disk loses both.
- Keep at least the backup horizon plus margin of daily copies.
- Test a restore of the ledger along with each database restore drill.

**Restoring.**
- **The database only.** Follow [restoring a backup](SETTINGS_PRIVACY.md#restoring-a-backup):
  1. Stop the backend.
  2. Run `reconcile --backend-stopped`, which also catches up the watermark.
  3. Start the backend. Until reconciled, startup refuses with `database_behind_ledger`.
- **The ledger from a backup.** The database's watermark is newer than the copy, so startup refuses with `ledger_truncated`. Use the newest copy you have and merge older ones with `reconcile --ledger COPY`.
  - If the database must also go back, restore both and reconcile.
  - Never re-`init` over a restored database. `init` refuses a bound database anyway.
- **Both, to an older consistent state.** That can't be detected. It is the same as losing the deletions made since, and why the ledger's backups must be independent.

## Monitoring and logs

- **Logs.** Both containers log to Docker's `json-file`, limited to 5 × 10 MB each. The backend logs JSON (`LOG_FORMAT=json`), with no message, transcript, diary, mood or saved-detail content, and no secret. Uvicorn's access log is off; the backend's own request log holds the method, route and status. Read them with `docker compose logs backend`.
- **Probes.** Watch `https://<domain>/api/health/ready` from an external uptime monitor. Several have free tiers; none is configured.
- **Alerts.** Alert on:
  - any `deletion_ledger_refused`, `account_deletion_ledger_corrupt` or CRITICAL line;
  - `readiness_failed`;
  - repeated provider errors;
  - a container restarting.
- **Metrics.** `METRICS_TOKEN` enables `GET /internal/metrics`, reached from the host (`docker compose exec backend …`); Caddy doesn't route it.

## Hosting (recommendation, not chosen)

The smallest setup that fits: one VM with a public IPv4 address, a persistent disk and Docker Engine, in or near Mumbai to sit near Supabase's `ap-south-1` region.
- **Size.** 2 vCPU, 4 GB RAM and 40 GB SSD leaves room for both containers (0.4–0.45 GiB measured at rest), Stockfish, image updates and logs.
- **Price.** VMs of that size cost very roughly US$5–25 a month. Prices change; check before choosing.
- **What it needs:**
  - inbound 80 and 443 (UDP 443 for HTTP/3);
  - an A record (AAAA too, with IPv6) for the domain;
  - outbound HTTPS to Supabase, Groq and the certificate authority;
  - Docker Compose v2.
- **What depends on the provider:**
  - IPv6, which the direct Supabase connection needs; the session pooler doesn't;
  - disk snapshots, which are not a substitute for independent ledger backups;
  - the firewall.
- **What depends on the Supabase plan:**
  - the backup horizon (`ACCOUNT_DELETION_BACKUP_DAYS`) and point-in-time recovery;
  - the free tier pauses idle projects;
  - connection limits;
  - custom SMTP for sign-in email.

Nothing has been bought, and no provider has been chosen.

## Licences

JoySide AI is GPL-3.0 because of Chess ([licences](CHESS.md#licences)). The backend image contains Stockfish (GPL-3.0) with its `Copying.txt` and `AUTHORS` in `/opt/stockfish`. Anyone given a copy of an image must be able to get the corresponding source; serving the app over a network doesn't distribute the image. The two fonts are SIL OFL 1.1, with their licences served from `/licenses/`.

## Troubleshooting

| Code or symptom | Meaning | What to do |
| --- | --- | --- |
| `DeploymentConfigError: … refuses these settings: <codes>` | Unsafe production settings | Fix each code ([configuration](#configuration)) |
| `ledger_not_initialised` | Protected, but no ledger was ever made | `ledger init` with the backend stopped |
| `ledger_unbound` | A ledger exists but the database has no binding (restored from before `init`, or the wrong database) | Reconcile, then `ledger bind` |
| `volume_not_mounted` | The ledger folder isn't a mount (volume missing from Compose) | Mount the external volume |
| `ledger_missing`, `marker_mismatch` | Empty or wrong volume | Mount the right volume, or restore it from its backup |
| `ledger_permissions`, `ledger_path_unsafe` | Ownership, mode or a link | Folder 700 and file 600, owned by uid 10001, no links |
| `ledger_path_changed` | `ACCOUNT_DELETION_LEDGER_PATH` differs from the binding | Put it back, or `ledger bind --path` to move it |
| `ledger_corrupt`, `ledger_header` | A line fails its checksum or link | Don't edit it. Keep the file, restore the newest good copy, merge with `reconcile --ledger` |
| `ledger_truncated` | The ledger is older than the database's watermark (an older copy) | Find a newer copy; merge copies with reconcile |
| `ledger_diverged`, `ledger_wrong_deployment` | Another ledger, or a changed line the database recorded | Mount this deployment's ledger |
| `database_behind_ledger` | The database was restored | `reconcile --backend-stopped` |
| `database_older_than_ledger` | The ledger was compacted past this database's watermark (a very old database) | Restore a newer database, then reconcile |
| `CheckpointSchemaError` | The checkpoint tables weren't provisioned | `python -m app.db.migrate` |
| Schema out of date | The image is newer than the database | `python -m app.db.migrate` |
| `database_watermark_regressed` | The database was restored, or its binding changed, while the backend ran | Stop the backend, `reconcile --backend-stopped`, start again |
| 503 on every request, `/api/health/ready` failing `ledger` | The ledger failed while serving | `ledger check`, fix the cause, restart |
| Caddy can't get a certificate | DNS not pointing here, or ports 80 and 443 closed | Check both; Caddy retries on its own |

## Security assumptions and residual risks

**Assumptions.**
- Only the operator can write the ledger volume, the database and the host. Anyone who can write the ledger can replace it with a consistent forgery; the chain detects accidents and partial damage, not a determined administrator.
- Clocks are roughly in sync (leases, grants, retention).
- One backend process serves the deployment.

**Residual risks** (not fixable in code alone):
1. **A coordinated rollback** of the database and the ledger, to an older consistent state, can't be detected. Independent, access-restricted ledger backups are the mitigation.
2. **A triple fault.** The database restored to before `ledger init`, the ledger volume lost and the environment changed to `development` together leave no anchor. Production images set `production`, which keeps one anchor.
3. **A ledger failure is sticky.** Once found, it stops the backend serving until an operator fixes the cause and restarts. That is intended: availability is traded for not serving data a deletion should have removed.
4. **No edge rate limiting.** The limits are per process, in memory, and reset on restart.
5. **Not verified live:**
   - Supabase's TLS certificate with `verify-full`, on the pooler or the direct connection;
   - its admin API and real OTP email delivery;
   - Caddy's ACME issuance on a real domain;
   - a host's firewall and backups;
   - real Groq latency through the 180 s proxy timeout.
6. **Unresolved dependency advisories** in `orjson` and Pillow, with no fixed version published, and unreachable as deployed ([audits](#dependency-audits)).
7. **The two new CI jobs are new.** Their first run passed; keep them unrequired until they have been stable for a while.

## CI

[.github/workflows/ci.yml](../.github/workflows/ci.yml). Branch protection relies on two job names, which stay as they are: `Frontend Tests and Build` and `Backend Tests`. `Chess Engine` stays too. Two jobs were added, neither required:
- **PostgreSQL Smoke.** A `postgres:18.7-alpine` service container (pinned by digest, trust auth, no password), the PostgreSQL 18 client tools from the PostgreSQL apt repository, and `pytest tests/smoke_postgres*.py`.
- **Containers.** `uv lock --check` and the export comparison with the pinned uv image, then `bash deploy/tests/run.sh` (both images, the smoke test and the browser check with the runner's Chrome).

All Python installs in CI are now hash-checked: `requirements-build.txt`, then `requirements-dev.txt` with `--no-build-isolation`. No job needs a secret. First run on the pull request, [run 52082033657](https://github.com/NJ018/saathi/actions/runs/52082033657) at `459771e`: Backend Tests 3,857, Frontend Tests and Build 576 and the build, Chess Engine 19, PostgreSQL Smoke 70, and Containers (the lock checks, then 88 of 88 container and browser checks with amd64 images). After the merge, [run 52086567346](https://github.com/NJ018/saathi/actions/runs/52086567346) on `main` at `73d552f` passed all five again.

## Remaining blockers

Before private staging with synthetic accounts:
1. A host and a domain (owner's choice and purchase).
2. A Supabase staging project, its CA file, and a check that `verify-full` works on the chosen endpoint.
3. `deploy/.env` and `deploy/production.env` on the host, then the [first deployment](#first-deployment) steps.

Before real users, additionally:
- **Account deletion:**
  - ledger backups off the host, encrypted;
  - a confirmed backup horizon;
  - the Supabase secret key;
  - one deletion and one restore drill on staging, with approval.
- **Sign-in and monitoring:**
  - custom SMTP for sign-in codes;
  - an uptime monitor and alerts.
- **Policies:**
  - a privacy policy, terms and an age policy;
  - the rest of the audit's beta list.
