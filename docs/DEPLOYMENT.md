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
| `USAGE_LIMITS_ENABLED`, `USAGE_DAILY_*`, `USAGE_GLOBAL_DAILY_*` | `true`, and every chat-turn, token and voice-note budget above 0 | Reserved before every provider call. 0 means no limit, so staging and production refuse it ([provider limits](#provider-limits)) |
| `RELAX_STORY_GLOBAL_DAILY_LIMIT`, `RELAX_STORY_GLOBAL_DAILY_ATTEMPTS` | Above 0 | Written stories across all accounts; refused at 0 |
| `PROVIDER_MAX_CONCURRENCY`, `PROVIDER_QUEUE_SECONDS` | 8 and 20 | Requests calling Groq at once, and how long others wait ([provider concurrency](#provider-concurrency)) |
| `AUTH_SIGNUPS` | `invite` (set by the image) | Only invited addresses get a sign-in code; production refuses `open` ([beta access](#beta-access)) |
| `MINIMUM_AGE` | `18` (set by the image) | Younger profiles refused; production refuses less than 18 |
| `COST_GROQ_*` | Groq's prices | Cost estimates in `/internal/metrics` only; billing is Groq's |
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
- `tracing_enabled`: `LANGSMITH_TRACING`, `LANGSMITH_TRACING_V2`, `LANGCHAIN_TRACING` or `LANGCHAIN_TRACING_V2` on;
- `usage_limits_off`, and `budget_unlimited:<SETTING>` for each per-account and global chat-turn, token and voice-note budget, and the global story and story-attempt budgets, that is 0. A budget left out of `production.env` is 0 for tokens and global stories, so leaving one out stops the backend instead of lifting the cap;
- `signups_open`: `AUTH_SIGNUPS=open`;
- `minimum_age_below_18`.

Production also refuses two more:
- `database_tls_not_verified`: `sslmode` other than `verify-full` or `verify-ca`.
- `groq_endpoint_changed`: `GROQ_API_BASE` or `GROQ_BASE_URL` set. Only the test stack sets them, for its scripted Groq.

Staging allows `https://localhost` origins and an unencrypted database connection, for the isolated test stack.

## Beta access

The image starts invite-only and adults-only, and staging and production refuse to loosen either ([app/deployment.py](../backend/app/deployment.py)).

**Invite-only sign-in (`AUTH_SIGNUPS=invite`).**
- The backend asks Supabase for a code with `create_user: false`, so only an address that already has a Supabase user gets one.
- Every address gets the same answer, `{"ok": true}`, and the dialog says "If <address> can sign in to JoySide AI, a one-time code is on its way." Supabase's "no such account" answer, and its limit on emails to one address (which only existing accounts reach), are logged as `sign_in_code_not_sent` with a reason and no address. Other Supabase failures still answer 503.
- **Also switch sign-ups off in Supabase** (Authentication › Sign In / Providers › "Allow new users to sign up"). The publishable key isn't a secret, so this is what stops someone creating an account by calling Supabase directly; `AUTH_SIGNUPS` is the second layer and keeps the answers neutral.
- **Adding a tester:** Authentication › Users › Add user › Create new user, with their email, any long random password (it's never used) and **Auto Confirm User** ticked. Whether an *invited* (unconfirmed) user can get a code is unverified; check on staging.
- **Removing a tester:** delete the account in the app (Settings › Privacy and data), so the deletion ledger records it. Deleting the Supabase user alone leaves their data in JoySide AI's database.

**Minimum age (`MINIMUM_AGE=18`).** A profile under 18 gets 422 `age_below_minimum` and isn't saved. No companion answers an account without a saved age of at least 18: chat, voice notes, games, groups, Discuss, Relax and saved details all check it through `eligibility.ensure_eligible` and answer 403 `age_below_minimum` before any budget or provider is touched. Settings, export and deletion stay open. The age is what the person says; the policy must say so.

## Provider limits

Three layers bound what Groq can cost and how hard it's driven:
1. **Daily budgets** in the database, per account and across all accounts, reserved before each call ([configuration](#configuration)). Recommended beta values are in [production readiness](PRODUCTION_READINESS.md#budgets-for-a-closed-beta) and `production.env.example`.
2. **The provider cap**, below.
3. **Groq's own monthly spend limit**, which you set in Groq's console. It is the only hard stop on money.

### Provider concurrency

`PROVIDER_MAX_CONCURRENCY` (8) requests may call Groq at once in the one backend process ([provider_gate.py](../backend/app/services/provider_gate.py)). A request holds one place for all its provider work: a chat turn (game lines, Discuss and Relax talk included), a group turn, a written story, or a voice note's transcription.
- Others wait up to `PROVIDER_QUEUE_SECONDS` (20). Then a chat or group turn answers 503 `busy` ("Companions are busy right now. Try again in a moment.") with `Retry-After: 10` and its budget back, and a story is "unavailable" with its budget back.
- The local crisis reply never waits.
- `GET /internal/metrics` reports `provider_gate`: places in use, requests waiting, and busy refusals since start. A `provider_busy` warning is logged with counts.

Raise it only with Groq's rate limits for your plan in mind; one worker serves the whole deployment.

### Provider spend limit

Set in Groq's console (Settings › Billing › Limits): a monthly limit with alerts at 50, 75 and 90% ([spend limits](https://console.groq.com/docs/spend-limits)). It covers the whole Groq organisation, and Groq updates spend every 10–15 minutes, so it can overshoot slightly.

Once it's reached, Groq answers `400 blocked_api_access`. JoySide AI then:
- answers companion requests with 503 `ai_paused`: "Companion replies are paused for now. Everything else in JoySide AI still works. Try again later." Diary, mood, scrapbook, Settings, games' moves and everything else without a model keep working;
- logs one CRITICAL `provider_spend_blocked` a minute, wherever the block was caught, for alerts.

Other provider failures also show people plain words only; what to fix goes to the log: `provider_auth_failed` (CRITICAL: the key), `provider_unavailable` (a model setting), `provider_quota` (Groq's rate limit; 503 with `Retry-After: 60`) and `provider_error`.

## Database connection

- **TLS, verified.** Download the certificate authority file from the Supabase dashboard (Database settings, SSL configuration). Put it at `deploy/secrets/database-ca.crt`, or wherever `SAATHI_DATABASE_CA_FILE` points. Compose mounts it read-only at `/run/secrets/database-ca.crt`. `sslmode=verify-full` checks the chain and the host name. The same URL reaches both SQLAlchemy (psycopg 3) and LangGraph's PostgreSQL saver, which uses it as a libpq connection string.
- **Which endpoint.** Use the direct connection (if the host has IPv6) or Supavisor's **session** pooler on port 5432. Don't use the transaction pooler (port 6543): SQLAlchemy's psycopg driver prepares statements after five uses, and the deletion fence relies on transaction-scoped locks held across statements. LangGraph's saver already disables prepared statements (`prepare_threshold=0`).
- **Unverified live.** Whether Supabase's session pooler presents a certificate that verifies against the dashboard's CA file with `verify-full` hasn't been tried. If it doesn't, use the direct connection; don't lower `sslmode`. Production refuses anything below `verify-ca`.
- **Connections.** One backend uses at most SQLAlchemy's pool (5, plus 10 overflow), plus 1 for the checkpoint saver, plus 1 or 2 for the migration and operator commands.

## Supabase setup

For each environment (staging and production are separate projects, with separate keys and data). Nothing here has been done.

| Setting | Where | Value |
| --- | --- | --- |
| Region | New project | Mumbai (`ap-south-1`), near the host |
| Plan | Billing | Pro for real users (daily backups, never paused); Free can do for staging ([G15](PRODUCTION_READINESS.md#g15-supabase-plan)) |
| Data API | Project Settings › Data API | Off, or no schema exposed: only the backend reaches the database, through PostgreSQL |
| CA file | Database › Settings › SSL configuration | Download to `deploy/secrets/database-ca.crt` |
| Connection | Connect | The session pooler on port 5432 (IPv4), or the direct connection from an IPv6 host; `sslmode=verify-full` ([database connection](#database-connection)) |
| Sign-ups | Authentication › Sign In / Providers | "Allow new users to sign up" off ([beta access](#beta-access)) |
| Email OTP | Authentication › Sign In / Providers › Email | Email provider on; OTP expiry 600 s; OTP length 6 |
| Site URL | Authentication › URL Configuration | `https://<domain>`. The app uses codes, not links, so no redirect URLs are needed |
| SMTP | Authentication › Emails › SMTP Settings | [Email](#email); sender name `JoySide AI` |
| Templates | Authentication › Emails › Templates | [REBRANDING.md](REBRANDING.md#supabase-email-text), or `deploy/supabase/update_email_templates.py` |
| Email rate limit | Authentication › Rate Limits | Leave the default until real use shows otherwise; the app adds its own: 5 code requests an hour per address, and 30 an hour per IP address |
| Secret key | Project Settings › API Keys | A `sb_secret_…` key for `SUPABASE_SECRET_KEY` only; never in the frontend |
| Backups | Database › Backups | Confirm the retention, then set `ACCOUNT_DELETION_BACKUP_DAYS` to the longest of it and your own backups' |

## Email

Supabase's built-in email can't serve real users: 2 messages an hour, to team addresses only ([G16](PRODUCTION_READINESS.md#g16-email-needs-custom-smtp-and-a-sending-domain)). With a transactional provider (Resend's free tier is the recommendation; nothing is signed up for):
1. **Verify a sending domain**, such as `mail.<domain>`, in the provider. Add the DNS records it gives you:
   - **SPF:** a `TXT` record allowing the provider to send;
   - **DKIM:** the provider's `TXT` or `CNAME` key records;
   - **DMARC:** `_dmarc.<domain>` `TXT` `v=DMARC1; p=none; rua=mailto:<postmaster address>`, tightened to `p=quarantine` once reports look clean.
2. **Create an SMTP credential** in the provider.
3. **Enter it in Supabase** (Authentication › Emails › SMTP Settings): host, port 465 or 587, user, password, sender `JoySide AI <no-reply@mail.<domain>>`.
4. **Set the templates**, then send a code to yourself and check it arrives, isn't marked as spam, and shows SPF, DKIM and DMARC passing in the message headers. That is a live step, needing your approval.

The SMTP password lives only in Supabase. JoySide AI's backend never sends email itself.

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

**Environment:** the production (or staging) host only, as an operator in the `docker` group. **Prerequisites:** [host security](#host-security) done; Docker Engine and Compose v2; the domain's DNS pointing at the host; ports 80 and 443 open; the [Supabase setup](#supabase-setup) and [email](#email) done; a release built by the [Release workflow](#releases), or `--build` to build on the host.

```sh
git clone https://github.com/NJ018/saathi.git /opt/joyside-ai && cd /opt/joyside-ai/deploy
cp compose.env.example .env                    # set SAATHI_DOMAIN, SAATHI_ACME_EMAIL, and the backup settings
cp production.env.example production.env && chmod 600 production.env   # fill in every placeholder
mkdir -p secrets && cp /path/to/supabase-ca.crt secrets/database-ca.crt
docker volume create saathi-deletion-ledger     # once; Compose never creates it
deploy/ops/deploy.sh --first <commit-sha>       # asks you to type "initialise saathi-production" before ledger init
```

`deploy.sh --first` runs, stopping at the first problem: the [checks](#operations-scripts), the images, the new image's settings check, `python -m app.db.migrate`, `ledger init` (after your typed confirmation) and `ledger check`, then `docker compose up --wait` and the [smoke checks](#operations-scripts) through Caddy. By hand, the same steps are:

```sh
docker compose run --rm backend python -m app.db.migrate
docker compose run --rm backend python -m app.accounts ledger init --deployment saathi-production --backend-stopped
docker compose run --rm backend python -m app.accounts ledger check
docker compose up -d
docker compose ps                               # both healthy
curl -fsS https://<domain>/api/health/ready
```

Name the staging deployment `saathi-staging` (`SAATHI_DEPLOYMENT_NAME` in `deploy/.env`), so its ledger can never be mistaken for production's.

What happens when something is missing:
- `docker compose up` refuses to start without the external volume.
- A backend started without the volume mounted refuses with `volume_not_mounted`.
- With an empty replacement volume, it refuses with `ledger_missing` or `marker_mismatch`, because the database stays bound to the original ledger.

Each of these was tested in the container ([local container testing](#local-container-testing)).

To stop: `deploy/ops/compose.sh stop` (SIGTERM; requests in flight finish, within 40 s). To start again: `deploy/ops/compose.sh up -d`. Use `compose.sh` rather than `docker compose` once a release is deployed: it keeps the deployed release's images. Never use `docker compose down --volumes` on the production project: it would remove Caddy's certificates (`compose.sh` refuses it). The ledger volume is external, so Compose won't remove it.

## Releases

**Building one.** Actions › Release › Run workflow, with the full SHA of a commit on `main` whose CI passed ([release.yml](../.github/workflows/release.yml)). It checks both, runs the same container test as CI, then publishes the tested images as `ghcr.io/nj018/joyside-ai-backend:<sha>` and `ghcr.io/nj018/joyside-ai-web:<sha>`. It deploys nothing, and uses no repository secret (the registry login is the run's own token). It runs in the `release` environment: add yourself as its required reviewer (Settings › Environments) to approve each one.
- **Registry access.** New packages are private. Make the two packages public (they hold only what the public repository builds), or log the host in with a token that can only read packages: `docker login ghcr.io -u <user>` with a classic token scoped `read:packages`.
- **Not yet run.** GitHub only offers a workflow once it's on `main`.

**Updating.** On the host: `deploy/ops/deploy.sh <sha>`. In order:
1. checks (files, the settings file's mode, the ledger volume, 2 GB free);
2. pulls the release's images;
3. checks the new image's settings (it refuses unsafe ones before anything stops);
4. a backup ([backups](#backups-and-restore));
5. stops the old backend (Caddy answers 502 for the API meanwhile);
6. `python -m app.db.migrate`, then `ledger check`;
7. starts the new containers and waits until they're healthy;
8. the smoke checks through Caddy.

It records the release in `deploy/state/` (`current-release`, `previous-release`, `release.env`). Nothing deploys on a push to `main`.

**Restarting** keeps the same release: `deploy/ops/compose.sh restart backend`.

### Rollback

`deploy/ops/rollback.sh [<sha>]` goes back to the previous release, or the one named, only if that release expects the schema revision the database is at. It asks you to type `roll back to <sha>`, replaces the containers, waits for readiness and runs the smoke checks.

**When it refuses** (the release expects another schema), roll forward with a fix instead: no downgrade runs automatically, and `0012` and `0011` refuse to downgrade with deletion records anyway ([upgrading](#upgrading)). Going back across a migration means restoring the database from before it, with that release, and reconciling ([backups](#backups-and-restore)): deletions made since are run again, but everything else written since is lost. That is rarely better than a fix. The ledger is never rolled back.

## Operations scripts

In [deploy/ops](../deploy/ops), run from the repository's checkout on the host (environment: production or staging host, an operator in the `docker` group). They read `deploy/.env` and `deploy/production.env`, print no secret, never prune, and never delete a volume.

| Script | What it does | Changes anything? |
| --- | --- | --- |
| `deploy.sh [--first] <sha>` or `--build` | A [first deployment or an update](#releases) | Yes. `--first` asks you to type `initialise <name>` before `ledger init` |
| `rollback.sh [<sha>]` | [Rollback](#rollback) to a release with the same schema | Yes, after you type `roll back to <sha>`; refuses across schemas |
| `backup.sh [--caddy]` | Encrypted backups, sent off the host ([backups](#backups-and-restore)) | Writes backups; removes this host's copies older than `SAATHI_BACKUP_KEEP_DAYS` |
| `restore-drill.sh <prefix>` | A [restore drill](#restore-drill) on throwaway containers | Only its own throwaway objects |
| `smoke.sh https://<domain>` | Read-only checks through Caddy: readiness, the page and its headers, HSTS and the HTTP redirect, an app route, `/api`, a private route's 401, a JSON 404, the status page's `no-referrer`, the legal pages, closed metrics | No |
| `status.sh` | The release, containers and restarts, readiness, the schema, `ledger check`, disk, memory | No |
| `logs.sh [--alerts] [--since 24h] [service]` | The containers' logs, or only the lines that need you | No |
| `compose.sh <args>` | `docker compose` with the deployed release's images; refuses `--volumes` | As the command does |
| `healthcheck.sh` | For cron: [monitoring](#monitoring) | Writes its state only |

Tested in the container stack ([local container testing](#local-container-testing)): `deploy.sh --build` as an update, `backup.sh`, `restore-drill.sh`, `smoke.sh`, `rollback.sh` and its refusal across schemas. Not yet run anywhere: `deploy.sh --first` and pulling from the registry, `status.sh`, `logs.sh` and `healthcheck.sh`; they were syntax-checked and read through, and need a real host.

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
- [scripted_groq.py](../deploy/tests/scripted_groq.py), a standard-library stand-in for Groq's chat API. It answers the safety check with `OK` and a companion turn with a fixed reply, and logs nothing. Marked messages make it wait (to test shutdown and the provider cap) or answer as Groq's spend limit does.

The backend is in `staging` with [test.env](../deploy/test.env), and has no route to the internet: its only network is internal (tested). Supabase isn't configured, so the tests sign in synthetic accounts by adding session rows to the test database, as the repository's browser checks do. The backend has no test-only sign-in path.

**What the runner does:**
1. Starts clean.
2. Builds the images.
3. Creates the ledger volume.
4. Runs `python -m app.db.migrate`, `ledger init` and `ledger check`.
5. Starts the stack.
6. Runs [smoke.py](../deploy/tests/smoke.py) and [browser.mjs](../deploy/tests/browser.mjs). The browser check drives headless Chrome through the DevTools protocol with Node 24's built-in WebSocket, and a throwaway profile.
7. Runs [ops.sh](../deploy/tests/ops.sh): the operations scripts for real, with a throwaway `age` key and a tools image (`age` and the PostgreSQL client, from the same pinned PostgreSQL image). `deploy.sh --build` as an update (its backup, the migration step, the ledger check, new containers and `smoke.sh`); the backup's files encrypted, mode 600 and free of the test's plain secrets; `restore-drill.sh` of that backup, leaving nothing behind; `rollback.sh` to the same schema; and `rollback.sh` refusing an image that expects another schema, before changing anything.
8. Removes the stack, and the release tags `deploy.sh --build` made.

The smoke checks cover:
- **Images:** non-root users; no secret, database, JoySide AI test or build tool in them; no credential or third-party font in the bundle; a real Stockfish search inside the image.
- **Routing:** `/`, an app route, the status page, built files, a missing built file, `/api`, `/api/`, unknown API paths and the closed operator routes.
- **Headers:** each security header present once, and HSTS in the production Caddyfile (`caddy adapt`).
- **Sessions:** the `__Host-` cookie through Caddy, and the cookie attributes on sign-out.
- **Origin:** writes refused from another origin and with no Origin.
- **Forwarded addresses:** forged forwarding headers don't escape the per-address limit.
- **Chat and Chess:** a chat turn and its replay; a Chess move by the real engine through the API.
- **Hardening:** a read-only root filesystem, no internet for the backend, only Caddy publishing a port (on loopback).
- **Beta access:** the image's own defaults are invite-only and 18; a profile under 18 is refused; no companion answers an account without a saved age.
- **Budgets under concurrency, on PostgreSQL:** nine turns at once from one account stop exactly at its daily limit, and five accounts at once stop exactly at the global limit.
- **The provider cap:** with every place held, the next turn waits, then answers 503 `busy` with `Retry-After` and its budget back; then turns are answered again.
- **Groq's spend limit:** 503 `ai_paused` in plain words, and a CRITICAL `provider_spend_blocked` log line.
- **Load:** concurrent chat turns, and resource measurements.
- **Restarts:** a restart, and recreating the container, keep sessions and the ledger.
- **Shutdown:** a turn in flight when SIGTERM arrives completes, then a clean stop.
- **Ledger refusals:** no ledger volume, an empty replacement volume, a changed ledger, the production profile with the test stack's settings, and switching to `development` with the ledger settings cleared. Each refuses to start.
- **Runtime damage:** with the ledger's permissions loosened while serving, readiness fails within seconds, private requests get 503 and liveness answers. After the fix and a restart, it serves again.

The browser check covers:
- all nine screens rendering with no CSP violation or script error;
- all eight games on Play Together;
- the fonts, the microphone, audio, pictures, a download and a chat turn;
- the deletion status page and its `no-referrer`;
- no request to another site.

Three full runs on 27 December, the last on the final code, each passed all 88 checks: 66 smoke and 22 browser. Phase B's results are in [load testing](#load-testing) and the [handoff](HANDOFF.md).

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

### Load testing

`python3 deploy/tests/load.py` against a stack left running by `bash deploy/tests/run.sh --keep` ([load.py](../deploy/tests/load.py)). It recreates the backend with [compose.load.yaml](../deploy/tests/compose.load.yaml) (budgets far above what it sends, and the production provider cap of 8) and puts it back afterwards; each client keeps one connection open, as a browser does. Groq is the scripted stand-in, which answers at once: **this measures JoySide AI's own overhead (Caddy, FastAPI, LangGraph, PostgreSQL, budgets, checkpoints), not Groq's latency or rate limits, and not a server's capacity.** Nothing leaves the machine.

On the MacBook (Apple silicon, Docker Desktop, linux/arm64), 28 December 2026, one run:

| Scenario | Requests | Per second | p50 | p95 | p99 | Statuses | Backend CPU peak | PostgreSQL connections peak |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 32 clients, `GET /api/personas` (public), 15 s | 24,106 | 1,606 | 17 ms | 27 ms | 119 ms | all 200 | 103% | 4 |
| 16 accounts, `GET /api/auth/me`, 15 s | 8,295 | 552 | 26 ms | 47 ms | 65 ms | all 200 | 99% | 13 |
| 16 accounts, a chat turn every 2.5 s each, 40 s | 256 | 6.3 | 451 ms | 2,623 ms | 3,033 ms | all 200 | 99% | 17 |
| 48 accounts, a chat turn every 2.5 s each, 40 s | 768 | 19.2 | 1,451 ms | 2,191 ms | 2,292 ms | all 200 | 100% | 17 |

The backend's memory stayed at 178–203 MiB.

**What it shows.**
- One Uvicorn worker is CPU-bound at about one core. Its own work for a chat turn (the graph, the checkpoint, budgets and the turn record) is roughly 50 ms of CPU, so it handled about 19 turns a second here before queuing; a cloud vCPU is usually slower than this laptop's.
- With real replies taking seconds, the binding limit is the provider cap: 8 turns at once at 2–4 s each is about 2–4 turns a second. A closed beta of 100 daily users at 20 turns each averages 0.02 turns a second, so there is wide room; bursts beyond the cap wait up to 20 s, then get `busy`.
- Database connections peaked at 17, within the pool (5 plus 10 overflow, plus the checkpoint saver).

**Not measured:** a real host, real Groq latency and rate limits, Chess searches under load (one at a time by design, up to 3 s of one core each), voice notes, and sustained runs over hours. Measure on staging before a public launch ([G12](PRODUCTION_READINESS.md#g12-no-load-test)).

**An earlier attempt was wrong, and is not reported:** it opened a new TLS connection for every request (Docker Desktop's port forwarding dropped many), and it tried to make room in the budgets by setting counters below zero, which the counters floor at zero, so the global budget stopped it.

## Backups and restore

| What | Where | Backup |
| --- | --- | --- |
| App data and checkpoints | Supabase PostgreSQL | Supabase's daily backups or point-in-time recovery (plan-dependent), and `backup.sh`'s own encrypted `pg_dump` of the `public` schema |
| Deletion ledger | The `saathi-deletion-ledger` volume | `backup.sh`: encrypted, sent off the host, away from the database's backups |
| Certificates | `caddy_data` | Optional (`backup.sh --caddy`): Caddy obtains them again (watch the certificate authority's rate limits) |
| Configuration | `deploy/.env`, `deploy/production.env`, `deploy/secrets/` | In the operator's password manager or secret store, never in Git or a backup file on the host |

**`deploy/ops/backup.sh`** (environment: the host; prerequisites: `age` installed, `SAATHI_BACKUP_RECIPIENT` set):
- **The database.** `pg_dump --format=custom --schema=public` in a throwaway PostgreSQL client container (`SAATHI_PG_IMAGE`, at least the server's major version), given only `DATABASE_URL` and the CA file. Verified TLS as the backend uses it.
- **The ledger.** `tar` of the volume, read-only, as the ledger's own user. With the backend running is fine: appends are single `fsync`ed lines, and a torn final line after the watermark is recognised as uncommitted.
- **Encryption.** Each stream goes straight into `age` to the recipient's public key; nothing is written unencrypted, and a failed copy leaves no file. The private key that decrypts them never comes to the host: keep it offline, with whoever may restore.
- **A manifest** with sizes, SHA-256 checksums, the release and the schema revision (no secret, no content).
- **Off the host.** `SAATHI_BACKUP_UPLOAD` runs once per file, for example `rclone copy --immutable {} remote:joyside-ai-backups` to object storage with versioning or object lock, in an account the database's administrators can't also restore over. Without it, the script warns: a copy on the same VM isn't disaster recovery.
- **Retention.** This host keeps `SAATHI_BACKUP_KEEP_DAYS` (7); set the off-host store's lifecycle too. **`ACCOUNT_DELETION_BACKUP_DAYS` must be at least the longest any database copy is kept, anywhere**: Supabase's and these.

**Schedule** (crontab of the operator, daily at 03:10 UTC, after Supabase's own):

```cron
10 3 * * *  /opt/joyside-ai/deploy/ops/backup.sh >> /var/log/joyside-ai-backup.log 2>&1
```

`healthcheck.sh` alerts when the last finished backup is older than 26 hours.

### Restore drill

`deploy/ops/restore-drill.sh <prefix>` (environment: any machine with Docker and the backup's files; prerequisites: `SAATHI_BACKUP_IDENTITY`, the private key file; the backend image of the backup's release, `SAATHI_DRILL_IMAGE`). It never touches the deployment:
1. checks the files' checksums against the manifest;
2. starts a throwaway PostgreSQL container and ledger volume on an internal network;
3. decrypts the database copy inside that container only, and restores it;
4. unpacks the ledger copy;
5. with the backend image, runs `ledger check`, `reconcile --backend-stopped` and `ledger check` again, as an operator reopening a restored deployment would;
6. prints counts only, and removes everything it created.

Reconcile's outcome is reported: every remembered deletion verified; accounts quarantined for review; or a deletion with a step only production can run (the sign-in identity, which needs the production Supabase key the drill never has). Run it monthly, and after any change to backups. A backup isn't proven until it has been restored.

**The staging drill before real users** goes further, with two synthetic accounts on staging and your approval: delete one in the app; check it can't sign in, its sessions are gone, its data, checkpoints and saved details are erased, its Supabase identity is gone and the other account is intact; then restore a database backup from before the deletion into staging and check the backend refuses to serve (`database_behind_ledger`) until `reconcile` deletes it again.

**Restoring production.**
- **The database only.** Follow [restoring a backup](SETTINGS_PRIVACY.md#restoring-a-backup):
  1. Stop the backend.
  2. Run `reconcile --backend-stopped`, which also catches up the watermark.
  3. Start the backend. Until reconciled, startup refuses with `database_behind_ledger`.
- **The ledger from a backup.** The database's watermark is newer than the copy, so startup refuses with `ledger_truncated`. Use the newest copy you have and merge older ones with `reconcile --ledger COPY`.
  - If the database must also go back, restore both and reconcile.
  - Never re-`init` over a restored database. `init` refuses a bound database anyway.
- **Both, to an older consistent state.** That can't be detected. It is the same as losing the deletions made since, and why the ledger's backups must be independent.

## Monitoring

Free and on the host; no analytics and no paid tool ([G11](PRODUCTION_READINESS.md#g11-no-monitoring-or-alerting)). Nothing here is set up yet.

- **Uptime, from outside.** A free external monitor (UptimeRobot, Healthchecks.io or similar) fetching `https://<domain>/api/health/ready` every minute and alerting you. It sees what users see, including the host being down.
- **Host checks.** `deploy/ops/healthcheck.sh` from the operator's crontab every 5 minutes:

  ```cron
  */5 * * * *  /opt/joyside-ai/deploy/ops/healthcheck.sh >> /var/log/joyside-ai-health.log 2>&1
  ```

  It checks readiness through Caddy, both containers healthy and not restarting, disk under 85%, at least 200 MB of memory free, the certificate's expiry (14 days' warning), the last backup's age (`SAATHI_BACKUP_MAX_HOURS`, 26) and alert lines in the backend's log since its last run. On any problem it runs `SAATHI_ALERT_COMMAND` with the list on its standard input (for example `mail`, or a script posting to a chat webhook); when all is well it fetches `SAATHI_HEARTBEAT_URL`, so a heartbeat monitor alerts if the checks stop.
- **Alert lines** (`deploy/ops/logs.sh --alerts`): any CRITICAL or ERROR, `deletion_ledger_refused`, `account_deletion_ledger_corrupt`, `readiness_failed`, `provider_busy`, `provider_spend_blocked`, `provider_auth_failed`, `provider_rate_limited` (Supabase refused to send a sign-in code; in invite-only mode the person was told one is on its way, so repeated lines mean codes aren't going out), or a traceback.
- **Logs.** Both containers log to Docker's `json-file`, limited to 5 × 10 MB each. The backend logs JSON (`LOG_FORMAT=json`), with no message, transcript, diary, mood or saved-detail content, and no secret; accounts appear as 12-character hashes. Uvicorn's access log is off; the backend's own request log holds the method, route and status. No copy leaves the host.
- **Metrics.** `METRICS_TOKEN` enables `GET /internal/metrics`, reached from the host only (`deploy/ops/compose.sh exec backend …`; Caddy answers 404): turn outcomes, latency percentiles, tokens, estimated cost from the `COST_GROQ_*` prices, and the provider cap's places in use. Counts reset when the process restarts; they are estimates, not Groq's billing.
- **Spend.** Groq's console shows real spend, with the spend limit's alerts. The app's daily budgets are reported in `provider_usage_daily` (quantities only).

## Host security

For the production and staging hosts (Ubuntu 24.04 LTS assumed). None is set up yet.
- **Access.** SSH keys only: `PasswordAuthentication no` and `PermitRootLogin no` in `/etc/ssh/sshd_config`. One named operator account with `sudo`; no shared logins.
- **Firewall.** `ufw default deny incoming`, then allow `22/tcp` (ideally from the operator's address only), `80/tcp`, `443/tcp` and `443/udp`. Also set the provider's own firewall the same way. Docker publishes only Caddy's ports; the backend and database have none.
- **Updates.** `unattended-upgrades` for security updates, and a monthly reboot window. Update images through [releases](#releases), never by hand in a container.
- **Docker.** Only the operator in the `docker` group (it is root-equivalent). Docker Engine and Compose from Docker's apt repository.
- **Files.** The checkout owned by the operator; `deploy/production.env` mode 600 (`deploy.sh` refuses otherwise); `deploy/secrets/` mode 700; `deploy/state/` and the backup folder 700, created so by the scripts.
- **Credentials.** The Groq key, Supabase keys, database password, metrics token and backup key live in the operator's password manager, and on the host only in `production.env`. Rotate a key at once if it may have leaked ([incident response](#incident-response)). The backup decryption key never comes to the host.
- **Logs.** Docker rotates containers' logs; the cron jobs append to `/var/log/joyside-ai-*.log`, which need a `logrotate` rule (weekly, 4 kept).

## Staging

A private copy of production, for synthetic accounts and team members only, before any real user. **Creating it needs your go-ahead**: it means a host, a domain or subdomain, and a Supabase project.
- **Separate everything:** its own Supabase project (Free is enough), database, keys and CA file; its own Groq key, ideally in a separate Groq organisation with a small spend limit, since Groq's limit covers a whole organisation; its own ledger volume and deployment name (`saathi-staging`); its own domain (such as `staging.<domain>`) and host or Compose project.
- **The same security as production:** the production image and profile (`SAATHI_ENVIRONMENT=production`), verified TLS, invite-only sign-in, 18+, finite budgets (smaller ones are fine), HTTPS.
- **No real data:** never copy production data or a local database into it.
- **Steps:** [Supabase setup](#supabase-setup), [email](#email), [host security](#host-security), then `deploy/ops/deploy.sh --first <sha>`, then the [restore drill](#restore-drill) and the staging deletion drill, then the [live smoke tests](#live-smoke-tests).

## Live smoke tests

Opt-in only: each run needs your approval and a spending limit you set (Groq's spend limit, and the app's budgets), and none has been run. On staging first, with synthetic accounts:
- **Sign-in:** a real code arrives (SPF, DKIM and DMARC pass); a wrong and an expired code are refused; repeated requests hit the limits; a new tester can sign in only once invited; sessions survive a browser restart and a backend restart; signing out and signing out other sessions work; the "confirm it's you" code works for a download.
- **Conversations:** real replies from each of the nine companions, in English, Hindi and Hinglish; context carries on; a saved detail is recalled; a temporary chat leaves nothing on the server; a retry replays; deleting a conversation's context; a voice note is transcribed.
- **Play Together:** all eight games start, play by their rules, save and resume, and Partner companions stay 18+.
- **The rest:** Home, Group Chats, My Diary, Mood Insights (cloud history stays off), Memory Lane, Relax Together, Settings, exports and sessions.
- **Safety and privacy:** direct and indirect crisis messages in all three languages; dependence and prompt-injection prompts; one account can't see another's data; a profile under 18 is refused; Voice Lounge and spoken replies stay off; the budgets stop at their limits.
- **Deletion:** the staging deletion and restore drill ([restore drill](#restore-drill)).

Record what was real and what was scripted in [HANDOFF.md](HANDOFF.md).

## Incident response

| What | First steps |
| --- | --- |
| The site is down | `deploy/ops/status.sh`, then `logs.sh --alerts`. A ledger refusal: [troubleshooting](#troubleshooting); don't bypass it. A host problem: the provider's console |
| `provider_spend_blocked` | Companion replies are paused; everything else works. Check spend in Groq's console for something unusual, then raise the limit or wait for the month |
| `provider_auth_failed` | The Groq key was revoked or is wrong: put a valid one in `production.env`, `compose.sh up -d backend` |
| A key or password may have leaked | Revoke and replace it at the provider (Groq, Supabase secret key, database password, metrics token), update `production.env`, restart. If a session cookie or the database may be exposed, sign everyone out: with the backend stopped, `DELETE FROM auth_sessions;` (it removes sign-ins only) |
| Data exposed, or a breach suspected | Keep logs and the host as they are, stop the backend if it's still happening, and follow your legal obligations to notify (decided with your legal review) |
| The database is lost or damaged | Restore from Supabase's backup or `backup.sh`'s, then reconcile ([restoring production](#backups-and-restore)) |

## Hosting (recommendation, not chosen)

The smallest setup that fits: one VM with a public IPv4 address, a persistent disk and Docker Engine, in or near Mumbai to sit near Supabase's `ap-south-1` region. Providers compared, with prices checked on 27 December 2026, and the monthly cost estimate: [production readiness](PRODUCTION_READINESS.md#hosting).
- **Size.** 2 vCPU, 4 GB RAM and 40 GB SSD leaves room for both containers (0.4–0.45 GiB measured at rest), Stockfish, image updates, backups and logs. A 2 GB VM can run it if images are built elsewhere (the [Release workflow](#releases)), with less headroom.
- **Price.** The recommendation, AWS Lightsail in Mumbai, is $12 a month for 2 GB and $24 for 4 GB.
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
| `usage_limits_off`, `budget_unlimited:<SETTING>` | A budget is off, or 0 (unlimited) | Set `USAGE_LIMITS_ENABLED=true` and the named setting above 0 in `production.env` |
| `signups_open`, `minimum_age_below_18` | `AUTH_SIGNUPS` or `MINIMUM_AGE` loosened | Remove them from `production.env`; the image's `invite` and `18` apply |
| 503 `busy` for users, `provider_busy` logged | Every provider place was taken for 20 s | Usually a burst; if it persists, check Groq's latency before raising `PROVIDER_MAX_CONCURRENCY` |
| 503 `ai_paused`, `provider_spend_blocked` logged | Groq's spend limit was reached | [Incident response](#incident-response) |
| `deploy.sh`: "is mode 644" | `production.env` is readable by others | `chmod 600 deploy/production.env` |
| `rollback.sh`: "needs schema …" | That release expects another schema | Roll forward ([rollback](#rollback)) |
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

All Python installs in CI are now hash-checked: `requirements-build.txt`, then `requirements-dev.txt` with `--no-build-isolation`. No job needs a secret. Containers also checks that every operations script parses, and runs them ([local container testing](#local-container-testing)). The manual [Release workflow](#releases) is separate ([CI.md](CI.md#release-workflow)). First run on the pull request, [run 52082033657](https://github.com/NJ018/saathi/actions/runs/52082033657) at `459771e`: Backend Tests 3,857, Frontend Tests and Build 576 and the build, Chess Engine 19, PostgreSQL Smoke 70, and Containers (the lock checks, then 88 of 88 container and browser checks with amd64 images). After the merge, [run 52086567346](https://github.com/NJ018/saathi/actions/runs/52086567346) on `main` at `73d552f` passed all five again.

## Remaining blockers

The full list, with release gates: [production readiness](PRODUCTION_READINESS.md#release-gates). In short:

Before private staging with synthetic accounts (owner actions; the code is ready):
1. A host and a domain (owner's choice and purchase).
2. A Supabase staging project ([Supabase setup](#supabase-setup)), its CA file, and a check that `verify-full` works on the chosen endpoint.
3. Custom SMTP for the staging domain ([email](#email)).
4. A Groq key with a spend limit, and the first release published ([releases](#releases)).
5. `deploy/.env` and `deploy/production.env` on the host, then `deploy/ops/deploy.sh --first` ([staging](#staging)).

Before real users, additionally:
- **Account deletion:** ledger and database backups encrypted and off the host on a schedule; a confirmed backup horizon; the Supabase secret key; the restore drill and the staging deletion drill, with approval.
- **Sign-in:** real codes delivered, with SPF, DKIM and DMARC passing.
- **Monitoring:** an uptime monitor, `healthcheck.sh` in cron, and where alerts go.
- **Policies:** the legal pages' content, identity and contacts, reviewed; the safety evaluations rerun live and read by a person.
- **GitHub:** `main` protected with the two required checks; Dependabot alerts on.
