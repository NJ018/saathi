# Production readiness

Where JoySide AI stands on the way to staging, a closed beta and a public launch, and the plan to get there. Phase A audit, 27 December 2026, against `main` at `0c12032`, on `feature/production-deployment`. It was read from the source, the migrations, the CI results and the repository settings, not from earlier docs alone. Nothing here has been deployed, bought or configured, and no live Groq, Supabase or email request was made.

**Phase B, 28 December 2026,** made the code and operations changes in [the plan](#plan), on the same branch: G1–G4 and G6–G12 are done as far as code can take them, each marked **Done** below. Verified offline and in the container stack only; nothing live.

How to deploy: [DEPLOYMENT.md](DEPLOYMENT.md). What changed in the rebrand: [REBRANDING.md](REBRANDING.md).

## Summary

- **Locally production-ready: yes, for the infrastructure.** The production images, Compose, Caddy, the migration step, the ledger protection and the health checks pass every automated check. CI at `0c12032` passed: backend 3,873, frontend 580, Chess 19, PostgreSQL smoke 70, and the container and browser test 101/101.
- **Ready for private staging: not yet, for setup only.** After Phase B the code is ready; staging needs a host, a domain, a Supabase staging project and custom SMTP ([owner actions](#owner-actions)). None of that is bought or configured.
- **Ready for a closed beta: no.** Phase B added invite-only sign-in, an 18+ gate, enforced budgets and draft legal pages. Still blocking it:
  - the legal pages' content, identity and contacts, and a review;
  - deletion and restore not yet drilled on real infrastructure;
  - real OTP delivery not yet tried;
  - monitoring not yet set up on a host;
  - the safety evaluations not yet rerun live.
- **Ready for a public launch: no.** It needs everything the closed beta needs, plus beta findings, conversation-context retention, load and real-device testing, monitoring and legal review.
- **The security, API cost and performance phase never started.** There is no branch, no pull request and no `docs/SECURITY_COST_PERFORMANCE.md`. Its concerns are covered in this audit instead.
- **The latest migration is still `0012_deployment_ledger`.**

## Classification

| Mark | Meaning |
| --- | --- |
| ✅ | Implemented and verified (automated, offline or in containers) |
| ⚙️ | Implemented; needs configuration |
| 🌐 | Implemented; needs live verification |
| ◐ | Partly implemented |
| ✖ | Missing |
| ⏸ | Intentionally deferred |
| ⛔ | Release blocker (for the stage named) |

## Readiness matrix

| Area | State | Notes |
| --- | --- | --- |
| Frontend (React/Vite), nine screens, eight games | ✅ | Production build behind Caddy; browser check through Caddy covers every screen, CSP, fonts, microphone, downloads ([DEPLOYMENT.md](DEPLOYMENT.md#local-container-testing)) |
| Backend (FastAPI, one Uvicorn worker), LangGraph | ✅ | Backend image, readiness, graceful shutdown tested in containers |
| Groq chat, safety and transcription | ✅ offline · 🌐 | Scripted in tests; real replies, latency and transcription unverified. The safety model `openai/gpt-oss-safeguard-20b` is a Groq **preview** model ("intended for evaluation purposes only") — see [G8](#g8-the-safety-model-is-a-groq-preview-model) |
| Supabase Auth (email OTP) | ✅ offline · ⚙️ · 🌐 | Needs custom SMTP and templates ([G16](#g16-email-needs-custom-smtp-and-a-sending-domain)); real delivery unverified |
| Registration | ✅ offline · ⚙️ | Invite-only (`AUTH_SIGNUPS=invite`, the image's default; production refuses `open`); testers are added in Supabase ([G2](#g2-registration-is-open)) |
| Age eligibility | ✅ offline | `MINIMUM_AGE=18` in the image: younger profiles refused, no companion answers without a saved age of 18+; self-reported ([G3](#g3-no-adult-only-gate)) |
| PostgreSQL (Supabase) | ✅ offline · 🌐 | Migrations, fences and concurrency tested on PostgreSQL 18; Supabase's session pooler and `verify-full` TLS unverified ([G14](#g14-database-connection-unverified-on-supabase)) |
| Migrations, explicit step, startup refusal | ✅ | `python -m app.db.migrate`; head `0012` |
| Stockfish | ✅ | In the image, checksum-verified; real engine tested in CI |
| Docker images, Compose, Caddy, HTTPS, headers, CSP | ✅ · ⚙️ | Pinned, non-root, read-only; HTTPS needs the real domain |
| Same-origin routing, `/api`, SPA fallback, status page | ✅ | Container smoke test |
| WebSockets or streaming | n/a | None exist (checked); nothing to proxy |
| Provider spending budgets | ✅ · ⚙️ | Reserved before calls, atomic, survive restarts; staging and production refuse budgets that are off or 0; tested under concurrency on PostgreSQL in the container stack. Groq's own spend limit is the owner's ([G1](#g1-spending-budgets-arent-enforced-by-the-production-profile)) |
| Provider concurrency | ✅ | `PROVIDER_MAX_CONCURRENCY` (8) caps provider work at once; others wait up to 20 s, then get 503 `busy` with their budget back ([G6](#g6-no-process-wide-cap-on-provider-calls)) |
| Provider failure handling | ✅ | Timeouts and retries bounded; Groq's spend limit answers 503 `ai_paused` and alerts the operator; users see no operator wording ([G7](#g7-provider-outages-and-spend-blocks)) |
| Account deletion, fencing, ledger, reconcile | ✅ offline · ⚙️ · 🌐 ⛔ beta | Needs the ledger volume, its off-host backups, the confirmed backup horizon, the Supabase secret key, and a staging drill |
| Health and readiness | ✅ | `/health`, `/health/live`, `/health/ready` |
| Monitoring and alerting | ◐ ⚙️ ⛔ beta | `deploy/ops/healthcheck.sh` for cron, with alerts and a heartbeat; needs a host, an uptime monitor and where alerts go ([G11](#g11-no-monitoring-or-alerting)) |
| Logs | ✅ · ◐ | JSON, content-free, rotated on the host; no off-host copy |
| Backups and restore | ✅ containers · ⚙️ ⛔ beta | `backup.sh` (encrypted with `age`, off-host upload) and `restore-drill.sh`, run in the container test; needs a key, off-host storage, a schedule and a drill on staging ([G10](#g10-operations-are-documented-not-scripted)) |
| Deployment automation and rollback | ✅ containers · 🌐 | Manual Release workflow to GHCR; `deploy.sh` and `rollback.sh` run in the container test; the workflow and a registry pull are unrun ([G9](#g9-no-release-workflow)) |
| Load and capacity | ◐ ⛔ public | `deploy/tests/load.py`, measured on this Mac's Docker with the scripted Groq ([DEPLOYMENT.md](DEPLOYMENT.md#load-testing)); no measurement on a real host or with Groq ([G12](#g12-no-load-test)) |
| Edge rate limiting | ◐ | App limits per process; Supabase limits OTP per IP and per user; none at Caddy ([G13](#g13-rate-limits-live-in-one-process)) |
| Legal pages, support and grievance contacts | ◐ ⛔ beta | Draft `/privacy.html` and `/terms.html`, linked from the footer and Settings, with placeholders for what only you can decide ([G4](#g4-no-legal-pages-or-contacts)) |
| Repository protection | ✖ | `main` has no branch protection or rulesets; Dependabot alerts off ([G5](#g5-main-isnt-protected)) |
| Dependency audits | ✅ · ◐ | `npm audit` 0; `pip-audit`: orjson and Pillow advisories with no fix, unreachable as deployed |
| Conversation-context retention | ⏸ ⛔ public | The server keeps remembered conversations until deleted (S9a/S9b deferred) ([G17](#g17-conversation-context-is-kept-indefinitely)) |
| Cloud diary and mood history | ⏸ | Off by default (`DIARY_CLOUD_ENABLED`, `MOOD_CLOUD_ENABLED`); stay off for the beta |
| Speech (ElevenLabs) and Voice Lounge | ⏸ | Off; production refuses them on |
| Cross-browser and real-device testing | ✖ ⛔ public | Chrome only so far |

## Findings

### G1 Spending budgets aren't enforced by the production profile

**What happens.** Every provider call reserves a daily budget first: chat turns, voice notes, Relax stories, and speech while it's off. Game lines, Discuss, Relax talk and group messages all count as chat turns. The reservation is an atomic database add, so concurrent requests can't overshoot, and the counters survive restarts. But:
- production starts with `USAGE_LIMITS_ENABLED=false`, which removes every limit;
- a global cap of `0` means unlimited, which is the default for tokens and for the global Relax story and attempt caps;
- tokens are counted only after each call, and no token budget is set by default.

**Fix (Phase B).** Production refuses all of these, by code:
- limits switched off;
- a zero global chat-turn, voice-note, token, story or story-attempt cap.

Recommended beta values are [below](#budgets-for-a-closed-beta).

**Done (Phase B).** Staging and production refuse `usage_limits_off` and `budget_unlimited:<SETTING>` for each per-account and global chat-turn, token and voice-note budget and the global story and story-attempt budgets ([app/deployment.py](../backend/app/deployment.py)). `production.env.example` carries the recommended values.

### G2 Registration is open

**What happens.** Sign-in asks Supabase to create any new user (`create_user: true`).

**Fix (Phase B).** Add `AUTH_SIGNUPS=invite` (production default) alongside `open`, and leave sign-up off in Supabase:
- with `invite`, sign-in sends `create_user: false`;
- a reply of "signups not allowed" gets the same neutral answer as success ("If this address can sign in, a code is on its way"), so nobody can find out which addresses have accounts;
- invited testers are added in Supabase (Authentication › Users › Invite, or create).

**Done (Phase B).** `AUTH_SIGNUPS` (`open` in development, `invite` in the image; staging and production refuse `open` as `signups_open`). In invite mode, Supabase's "no such account" answer, and its limit on emails to one address (which only existing accounts can reach), get the same `{"ok": true}` as a sent code, logged as `sign_in_code_not_sent` without the address. The sign-in dialog now says "If <address> can sign in to JoySide AI, a one-time code is on its way." Whether Supabase lets an invited but unconfirmed user receive a code is unverified: add testers with **Add user › Create new user** and **Auto Confirm User**, and check on staging.

### G3 No adult-only gate

**What happens.** Profiles accept any age from 1. Only Partner companions require 18+.

**Fix.** A closed beta for adults needs your decision on the age policy. Then Phase B adds `MINIMUM_AGE`. With it set to 18, onboarding and profile saves refuse younger ages with a clear message, and chat, games and every companion route refuse accounts whose stored age is below it. It's self-reported, which the policy must say.

**Done (Phase B), with 18 as you chose.** `MINIMUM_AGE` (1 in development, 18 in the image; staging and production refuse less). A younger profile gets 422 `age_below_minimum`; every companion route (they all go through `eligibility.ensure_eligible`) answers 403 `age_below_minimum` to an account without a saved age of at least 18, before any budget or provider is touched. Settings, export and deletion stay open.

### G4 No legal pages or contacts

**What's missing:** a privacy policy, terms, an age policy, a support contact and a grievance contact. Nothing in the app links to any of them.

**Fix.** These need your decisions:
- the legal identity;
- the contacts;
- a review.

Phase B can add static pages (`/privacy`, `/terms`) and footer and Settings links, with placeholder text clearly marked as a draft until you supply the content. The draft requirements are in [beta requirements](#legal-privacy-and-beta-access).

**Done as drafts (Phase B).** [privacy.html](../frontend/public/privacy.html) and [terms.html](../frontend/public/terms.html), each marked "Draft" with highlighted placeholders: the legal identity and address, the contacts, the effective date, the backup days, the email and hosting providers and regions, the Groq retention wording, and liability and governing law. They describe what the app does today and claim no compliance. The landing footer and Settings › About link to them.

### G5 `main` isn't protected

**What's off:**
- `main` has no branch protection and no rulesets;
- Dependabot alerts and security updates are disabled.

Secret scanning and push protection are on, and the repository is public.

**Fix (owner, in GitHub).** Protect `main` (pull request required), with `Frontend Tests and Build` and `Backend Tests` as required checks. Add PostgreSQL Smoke and Containers once they've proved stable. Turn on Dependabot alerts.

### G6 No process-wide cap on provider calls

**What happens.** One turn per conversation and two group generations per account are enforced, but many accounts can call Groq at once.

**Fix (Phase B).** Add `PROVIDER_MAX_CONCURRENCY`, default 8: a semaphore around every Groq call in the one worker. While it's full, a turn waits briefly, then gets 503 `busy` with `Retry-After`. That protects the Groq rate tier, memory and latency.

**Done (Phase B).** [provider_gate.py](../backend/app/services/provider_gate.py) holds one place for a request's whole provider work: a chat turn (game lines, Discuss and Relax talk go through it), a group turn, a written story, a voice note's transcription. A request waits up to `PROVIDER_QUEUE_SECONDS` (20), then gets 503 `busy` with `Retry-After: 10` and its budget back; a story is "unavailable" with its budget back. The local crisis reply never waits. `/internal/metrics` reports places in use, waiting and refusals.

### G7 Provider outages and spend blocks

**When the spend limit is hit,** Groq answers `400 blocked_api_access`. That becomes the generic 502 "could not complete the request", so people retry. Some provider messages are also written for operators ("Check its API key").

**Fix (Phase B):**
- `blocked_api_access` and 429 become 503 `ai_paused`, with "Companion replies are paused for now; everything else still works";
- a CRITICAL log line, for alerts;
- operator-only wording stays in the logs.

**When the safety model can't be reached** (corrected in Phase B). The Phase A text said every message would then get the crisis reply. That was wrong. The safety model isn't asked on an ordinary turn: the chat model answers first, and when Groq is down that call fails and the turn ends with an error, not the crisis reply. The safety model is asked only:
- when the chat model's answer was unusable after its retry (`guard`): then no answer from the safety model counts as a crisis, so it fails safe;
- for text the user chose to share from the diary or a mood check-in (`screen_shared`): then the turn goes on and the chat model judges the message.

So the crisis reply during an outage is limited to turns whose drafts were already unusable. Nothing was changed, and the earlier owner question matters only for that narrow case.

**Done (Phase B).** Groq's `blocked_api_access` answers 503 `ai_paused` ("Companion replies are paused for now. Everything else in JoySide AI still works."). Every provider message is now plain words; the operator's detail goes to the log as `provider_auth_failed` (CRITICAL), `provider_unavailable`, `provider_quota` or `provider_error`. A spend block caught anywhere (a chat turn, a game line, a story, the safety model) logs one CRITICAL `provider_spend_blocked` a minute. A 429 from Groq stays `provider_quota` ("getting a lot of messages right now"), with `Retry-After`, since it's a rate limit, not the spend limit.

### G8 The safety model is a Groq preview model

`openai/gpt-oss-safeguard-20b` is listed under Groq's **Preview Models**, which Groq describes as "intended for evaluation purposes only" ([models](https://console.groq.com/docs/models)). If Groq withdraws it, shared diary and mood text goes unscreened (the chat model still judges it), and a turn whose draft was unusable gets the crisis reply ([G7](#g7-provider-outages-and-spend-blocks), corrected). Ordinary turns don't use it.

**Fix.** Watch Groq's deprecation notices. `GUARD_MODEL` can switch to the production `openai/gpt-oss-20b`, but only after its classifier quality is re-evaluated, which needs approval for a live evaluation.

### G9 No release workflow

**What happens.** Images are built on the host and there's no registry.

**Fix (Phase B).**
- **Build:** a manual GitHub Actions workflow builds both images from a chosen commit, runs the container test, and pushes them to GHCR tagged with the commit SHA. GHCR is free for a public repository.
- **Deploy:** a deploy script on the host pulls those exact digests, checks the configuration, migrates if needed, starts the containers, waits for readiness and runs a post-deploy smoke check.
- **No automatic production deploys.** Approval goes through a GitHub environment with you as required reviewer, which you set up.

**Done (Phase B), unrun.** [release.yml](../.github/workflows/release.yml): started by hand with a full commit SHA; checks it's on `main` and CI passed; runs the container test; publishes the tested images as `ghcr.io/nj018/joyside-ai-backend:<sha>` and `joyside-ai-web:<sha>` with the run's own token; runs in the `release` environment, so you can require your approval. It has never run: GitHub runs a new workflow only once it is on `main`. The packages will be private at first; see [releases](DEPLOYMENT.md#releases).

### G10 Operations are documented, not scripted

**Fix (Phase B).** Add `deploy/ops/` scripts, each stating its environment and prerequisites:
- `backup.sh`: `pg_dump` plus the ledger and the Caddy state, encrypted with `age`, uploaded off-host;
- `restore-drill.sh`: on disposable infrastructure;
- `deploy.sh`, `update.sh`, `rollback.sh`;
- `logs.sh` and `status.sh`.

Destructive steps ask for a typed confirmation. The container test grows to cover a backup and restore round trip, and recreating the containers.

**Done (Phase B).** [deploy/ops](../deploy/ops): `deploy.sh` (first deployment and updates), `rollback.sh`, `backup.sh`, `restore-drill.sh`, `smoke.sh`, `status.sh`, `logs.sh`, `compose.sh` and `healthcheck.sh` ([operations scripts](DEPLOYMENT.md#operations-scripts)). The container test now runs `deploy.sh --build` as an update, the restore drill of the backup it took, a rollback, and a refused rollback across schemas ([deploy/tests/ops.sh](../deploy/tests/ops.sh)). `deploy.sh --first`, `status.sh` and `healthcheck.sh` were only syntax-checked and read through: they need a real host.

### G11 No monitoring or alerting

**Fix:**
- **Uptime (owner).** An external probe of `/api/health/ready` every minute, from a free tier such as UptimeRobot or Healthchecks.io.
- **Host checks (Phase B).** A cron script for disk, memory, container health, readiness, ledger status, certificate expiry and backup freshness. It pings a heartbeat monitor and emails on failure through the transactional provider.

No paid tools, and no analytics.

**Done (Phase B), unrun on a host.** [healthcheck.sh](../deploy/ops/healthcheck.sh) for cron every 5 minutes: readiness through Caddy, both containers healthy and not restarting, disk and memory, the certificate's expiry, the last backup's age, and alert lines in the log. It runs `SAATHI_ALERT_COMMAND` on a problem and pings `SAATHI_HEARTBEAT_URL` when all is well.

### G12 No load test

**Fix (Phase B).** Add a standard-library load script (`deploy/tests/load.py`) for the test stack with the scripted Groq. It measures requests per second, p50, p95 and p99 latency, CPU, memory, database connections, concurrent conversations, Chess searches and budget enforcement under concurrency. Nothing goes to Groq or Supabase.

**Done (Phase B).** [load.py](../deploy/tests/load.py); results in [load testing](DEPLOYMENT.md#load-testing). Budgets under concurrency moved into the smoke test, which runs in CI. They measure JoySide AI's own overhead on this Mac, not a server's capacity or Groq's.

### G13 Rate limits live in one process

**What exists.** App limits cover addresses and accounts, and Supabase adds 30 OTP requests per 5 minutes per IP and one email per 60 seconds per user. That's enough for an invite-only beta.

**Before a public launch,** edge limits need a Caddy build with a rate-limit module, or a CDN or WAF in front. That's an owner decision.

### G14 Database connection unverified on Supabase

**The options.** Supabase's direct connection is IPv6-only unless Pro's IPv4 add-on is bought. The session pooler (`aws-…pooler.supabase.com:5432`) is IPv4 on every plan, and supports prepared statements, session state and advisory locks ([connecting](https://supabase.com/docs/guides/database/connecting-to-postgres)). The transaction pooler doesn't, and stays ruled out.

**The plan:**
- use the session pooler, or the direct connection from a host with IPv6;
- use `sslmode=verify-full` with the dashboard's CA file;
- verify it on staging.

Connection limits are well inside what one backend needs: Micro allows 60 direct and 200 pooler connections. The backend uses at most about 18: a pool of 5 plus 10 overflow, the checkpoint saver, and the migration or operator commands.

### G15 Supabase plan

| | Free | Pro ($25/month) |
| --- | --- | --- |
| Automatic backups | None | Daily, kept 7 days |
| Pausing | After 1 week without activity | Never |
| Database | 500 MB | 8 GB, then $0.125/GB |
| Auth users | 50,000 MAU | 100,000 MAU |
| Spend cap | n/a | On by default |
| Point-in-time recovery | No | Add-on, $100/month per 7 days |

Source: [pricing](https://supabase.com/pricing), [backups](https://supabase.com/docs/guides/platform/backups).

**Staging** can use Free, with our own encrypted `pg_dump` backups. Its backup horizon is then whatever we keep.

**A closed beta should use Pro.** A paused project is an outage, and daily backups give account deletion a confirmed horizon. `ACCOUNT_DELETION_BACKUP_DAYS` must equal the longest retention of *any* backup: Supabase's 7 days, or our own encrypted dumps if they're kept longer. Free could work with our own daily dumps and an activity probe to prevent pausing, but pausing and recovery are risks you would carry.

### G16 Email needs custom SMTP and a sending domain

**The built-in service** sends "2 messages per hour", is "not meant for production use", and delivers only to the project team's addresses ([SMTP](https://supabase.com/docs/guides/auth/auth-smtp)). Free projects created on or after 3 June 2026 can't change templates on it at all.

**What's needed:**
- custom SMTP, which raises the limit to 30 per hour in the dashboard;
- a verified domain with SPF, DKIM and DMARC.

**Recommendation.** Resend's free tier (3,000 a month, 100 a day, SMTP included) covers a small beta. Its Pro plan is $20/month for 50,000. Amazon SES is $0.10 per 1,000, but needs production access ([Resend](https://resend.com/pricing), [SES](https://aws.amazon.com/ses/pricing/)).

**Templates.** The [template script](../deploy/supabase/update_email_templates.py) sets them. The recent-authentication code reuses the Magic Link template, so Phase B rewords it to cover both uses ("Your JoySide AI code … to sign in or confirm it's you").

**Done (Phase B).** Subject "Your JoySide AI code"; the text is in [REBRANDING.md](REBRANDING.md#supabase-email-text). Not applied to any Supabase project.

### G17 Conversation context is kept indefinitely

**What happens.** Remembered conversations' server context stays until the user deletes it or the account. The privacy policy must say so for a beta.

**Recommendation.** Add a retention limit before a public launch, for example 180 days since last use. It needs a design approval.

### G18 Live verification still owed

All of these need approval and a spending limit:
- real OTP delivery;
- the Supabase admin API (identity deletion);
- real Groq replies in three languages, and transcription;
- the deletion and restore drill on staging;
- Safari, Firefox and real phones.

## Hosting

Figures as stated on the providers' pages on 27 December 2026.

| Option | Size | Price/month | Region near users | Notes |
| --- | --- | --- | --- | --- |
| AWS Lightsail | 2 vCPU, 2 GB, 60 GB SSD | $12 | Mumbai (Mumbai plans get half the transfer: 1.5 TB) | IPv4 included; snapshots $0.05/GB ([pricing](https://aws.amazon.com/lightsail/pricing/)) |
| AWS Lightsail | 2 vCPU, 4 GB, 80 GB SSD | $24 | Mumbai (2 TB transfer) | Same AWS region as Supabase `ap-south-1` |
| DigitalOcean | 2 vCPU, 2 GB, 60 GB / 4 GB, 80 GB | $18 / $24 | Bangalore | IPv4 included; backups +20–30% ([pricing](https://www.digitalocean.com/pricing/droplets)) |
| Hetzner Cloud CPX22 | 2 vCPU, 4 GB, 80 GB NVMe | €26.99 excl. VAT (Singapore); €16.99–19.99 in Europe | Singapore (no India) | Cheapest in Europe, but far from Mumbai; the fetched page showed plans "currently unavailable" ([pricing](https://www.hetzner.com/cloud/regular-performance/)) |
| Oracle Cloud Always Free | — | $0 | — | Page unreadable (HTTP 403); not assessed |

**Recommendation: AWS Lightsail in Mumbai.**
- It's in the same AWS region as Supabase `ap-south-1`. Every chat turn makes several database round trips, so latency matters more than a few dollars.
- It has IPv4 and IPv6, simple firewalls and cheap snapshots.
- **Minimum viable: 2 GB at $12/month.** The backend measured 344–374 MiB and Caddy 22–68 MiB at rest, with Stockfish one 16 MB hash and one search at a time. That fits if images are built in CI and pulled from GHCR ([G9](#g9-no-release-workflow)), not built on the host.
- **With room to grow: 4 GB at $24/month.** It allows building on the host, more simultaneous turns and Chess searches, backups, and image updates beside the running containers.
- Snapshots (a few GB, about $1–3/month) are no substitute for the off-host ledger and database backups.

## Monthly costs

**Fixed, closed beta, recommended:**

| Item | Choice | Cost/month |
| --- | --- | --- |
| Host | Lightsail Mumbai 4 GB | $24 (2 GB: $12) |
| Supabase | Pro (one project) | $25 (Free: $0) |
| Staging Supabase | Free (a second project) | $0 |
| Staging host | A second 2 GB Lightsail, while staging runs | $12, or $0 if staging shares the beta host before launch |
| Domain | Registrar at cost, about $10–15/year | about $1 |
| Email | Resend Free | $0 (Pro $20) |
| Off-host backup storage | A few GB in object storage | under $1 |
| Monitoring | Free uptime and heartbeat tiers | $0 |
| **Total fixed** | | **about $50–62** (minimum about $13–25 with Free Supabase and a 2 GB host) |

Domain prices weren't readable on the registrars' pages, so that line is an estimate. Taxes are extra.

**Usage-dependent (Groq).** The model prices on Groq's [models page](https://console.groq.com/docs/models):

| Model | Used for | Input | Output |
| --- | --- | --- | --- |
| `openai/gpt-oss-120b` | Chat | $0.33 per million tokens | $0.71 per million tokens |
| `openai/gpt-oss-safeguard-20b` | Safety | $0.17 per million tokens | $0.36 per million tokens |

`whisper-large-v3` costs $0.111 per audio hour, with a minimum of 10 seconds billed per request.

Measured in this repository's live evaluations: about $0.0004–0.0007 per model call, and about 2,100–2,300 tokens per call. A chat turn makes 2–3 calls, so estimates use **$0.0018 per turn**.

| Daily active users | Model-backed messages/day | Voice notes/day | Estimated Groq/month |
| --- | --- | --- | --- |
| 10 | 200 | 10 | about $11 |
| 50 | 1,000 | 50 | about $56 |
| 100 | 2,000 | 100 | about $112 |
| 500 | 10,000 | 500 | about $560 |
| 1,000 | 20,000 | 1,000 | about $1,120 |

How the table was worked out:
- **Per user:** 20 model-backed messages a day (chats, group messages, game lines, Discuss, Relax talk), 1 voice note of about 30 s (about $0.001), and occasional Relax stories (about $0.003 each).
- **Heavy users:** at 60 messages a day, costs are about three times these.
- **What it is:** estimates, not billing. Prompt caching can halve repeated input costs.
- **The cap:** the global budgets bound the worst case whatever the use. At 2,000 chat turns a day the most a month can cost is about $110, plus voice notes and stories.

## Budgets for a closed beta

| Setting | Recommended | Why |
| --- | --- | --- |
| `USAGE_LIMITS_ENABLED` | `true` (production will require it) | |
| `USAGE_DAILY_CHAT_TURNS` / `USAGE_GLOBAL_DAILY_CHAT_TURNS` | 150 / 1,500 | About $2.70 a day at most |
| `USAGE_DAILY_CHAT_TOKENS` / `USAGE_GLOBAL_DAILY_CHAT_TOKENS` | 400,000 / 6,000,000 | About 4,000 tokens a turn |
| `USAGE_DAILY_VOICE_NOTES` / global | 30 / 300 | |
| `RELAX_STORY_DAILY_LIMIT` / `RELAX_STORY_GLOBAL_DAILY_LIMIT` | 3 / 60 | |
| `RELAX_STORY_DAILY_ATTEMPTS` / `RELAX_STORY_GLOBAL_DAILY_ATTEMPTS` | 6 / 120 | |
| `PROVIDER_MAX_CONCURRENCY` (new, [G6](#g6-no-process-wide-cap-on-provider-calls)) | 8 | |
| Groq monthly spend limit (Settings › Billing › Limits) | $50, alerts at 50, 75 and 90% | Org-wide and monthly; spend updates every 10–15 minutes, so it can overshoot slightly ([spend limits](https://console.groq.com/docs/spend-limits)) |
| Groq plan | Developer (paid) | The free tier allows `gpt-oss-120b` only 10 requests a minute and 100 a day, too few for a beta ([rate limits](https://console.groq.com/docs/rate-limits)) |
| Groq data controls | Zero Data Retention on | Groq keeps no inference data by default, but logs for abuse up to 30 days; ZDR stops that ([your data](https://console.groq.com/docs/your-data)) |

**What JoySide AI can say about Groq.** Only after ZDR is switched on and checked: "Groq is set not to retain our requests." Data is processed in the United States. Groq's page doesn't say either way whether data is used for training, so make no claim about it.

## Legal, privacy and beta access

These must exist before real users. None is written yet, and none may invent facts:
- **Privacy policy.** It must reflect the real behaviour:
  - browser storage;
  - server conversation context, with no retention limit yet;
  - saved details with consent;
  - usage records, kept 90 days;
  - backups for 7 days;
  - the deletion ledger;
  - Groq, in the US, with ZDR once on;
  - Supabase, in the region you choose (Mumbai recommended);
  - the email provider;
  - no end-to-end encryption, and deletion limited to what JoySide AI controls.
- **Terms of service, an age policy, a support contact and a grievance contact.** These need your legal identity and decisions.
- **Crisis resources.** The app already shows Tele-MANAS (14416). The policy should say JoySide AI isn't a crisis service.
- **AI disclosures.** The app already says "Your AI companion, always clearly AI" and "not a substitute for professional care". Keep them.
- **Invite-only, adults-only access:** [G2](#g2-registration-is-open), [G3](#g3-no-adult-only-gate).
- **Review.** A legal review before a public launch.

## Release gates

**Stage 1, private staging.** Needs:
- [G1](#g1-spending-budgets-arent-enforced-by-the-production-profile), [G6](#g6-no-process-wide-cap-on-provider-calls), [G7](#g7-provider-outages-and-spend-blocks) (Phase B);
- a host and domain;
- a staging Supabase project with `verify-full` TLS working;
- custom SMTP;
- the ledger volume and `ledger init`;
- the migration;
- readiness passing;
- secrets at mode 600;
- Groq budget and spend limit;
- access limited to team accounts ([G2](#g2-registration-is-open)).

**Stage 2, closed beta.** Additionally:
- [G2](#g2-registration-is-open) and [G3](#g3-no-adult-only-gate) enforced;
- legal pages ([G4](#g4-no-legal-pages-or-contacts));
- real OTP verified;
- a deletion and restore drill passing on staging, with two synthetic accounts;
- the backup schedule running and a restore tested;
- monitoring and alerts ([G11](#g11-no-monitoring-or-alerting));
- the safety evaluations rerun live and read by a person;
- branch protection ([G5](#g5-main-isnt-protected));
- Pro Supabase, or an accepted Free-plan risk.

**Stage 3, public launch.** Additionally:
- beta findings resolved;
- conversation retention ([G17](#g17-conversation-context-is-kept-indefinitely));
- load testing and capacity ([G12](#g12-no-load-test));
- edge rate limits ([G13](#g13-rate-limits-live-in-one-process));
- cross-browser and real-device testing;
- a legal review;
- a public-registration decision;
- understood operating costs.

## Plan

**Phase B: code and docs, in this worktree, one pull request** (approved 28 December 2026 with a minimum age of 18; done, see each finding):
1. **Spending:** production refuses disabled or unlimited budgets ([G1](#g1-spending-budgets-arent-enforced-by-the-production-profile)).
2. **Registration:** invite-only mode with neutral answers ([G2](#g2-registration-is-open)).
3. **Age:** a minimum-age setting, once you choose the age ([G3](#g3-no-adult-only-gate)).
4. **Concurrency:** the provider concurrency cap ([G6](#g6-no-process-wide-cap-on-provider-calls)).
5. **Spend blocks and errors:** clear handling of a spend block, and no operator wording shown to users ([G7](#g7-provider-outages-and-spend-blocks)). The outage-versus-crisis change only if approved.
6. **Releases and operations:**
   - a manual release workflow to GHCR, with a commit-SHA tag and a required approval ([G9](#g9-no-release-workflow));
   - deploy, update, rollback, backup, restore-drill, status and logs scripts ([G10](#g10-operations-are-documented-not-scripted));
   - a host health-check script ([G11](#g11-no-monitoring-or-alerting)).
7. **Verification:**
   - a load-test script, with measurements ([G12](#g12-no-load-test));
   - the container test extended with backup and restore, container recreation, budgets under concurrency, and a provider spend block.
8. **Email templates:** reworded for both sign-in and confirming it's you ([G16](#g16-email-needs-custom-smtp-and-a-sending-domain)).
9. **Pages:** draft legal pages and links, marked draft ([G4](#g4-no-legal-pages-or-contacts)).
10. **Docs:** DEPLOYMENT.md, this file, HANDOFF, PROJECT_STATUS, CI.md and the README.

All existing checks run again, and new tests cover each change.

**Phase C: owner setup (your accounts, payment and decisions).** It can run alongside Phase B. See [owner actions](#owner-actions).

**Phase D: staging deployment.** Only on your explicit go-ahead, once a host and domain exist: the commands in DEPLOYMENT.md, then the deletion and restore drill with synthetic accounts.

**Phase E: live smoke tests.** Only with your approval and a set spending limit: the checklist in DEPLOYMENT.md, Groq, OTP and the admin API.

**Phase F: closed beta.** When Stage 2's gates hold.

## Owner actions

1. ~~Decide the minimum age~~: 18, decided 28 December 2026.
2. **Optional:** whether a turn whose draft was unusable, during a safety-model outage, may answer 503 with the helpline instead of the crisis reply. A narrow case after the [G7 correction](#g7-provider-outages-and-spend-blocks); nothing changes unless you ask.
3. **Choose and buy the host,** Lightsail Mumbai 2 or 4 GB recommended, and **the domain**.
4. **Supabase:**
   - a staging project on Free;
   - production on Pro, or accept the Free plan's risks;
   - Mumbai region;
   - sign-ups off;
   - download the CA file;
   - the secret key;
   - confirm the backup horizon.
5. **Email:** sign up for Resend, or choose another provider. Add SPF, DKIM and DMARC for the domain, and enter the SMTP details in Supabase.
6. **Groq:** the Developer plan, a monthly spend limit with alerts, and Zero Data Retention.
7. **GitHub:**
   - protect `main` with the two required checks;
   - turn on Dependabot alerts;
   - add yourself as required reviewer of the `release` environment, which the Release workflow creates on its first run;
   - after the first release, make the two `joyside-ai-*` packages public, or give the host a read-only package token ([releases](DEPLOYMENT.md#releases)).
8. **Monitoring:** a free uptime and heartbeat monitor account, and where alerts go.
9. **Legal:** the legal identity, the support and grievance contacts, the privacy policy and terms content, and a review.
10. **Backups:** an off-host location for encrypted backups (object storage), an `age` key pair whose private key stays off the server, and who holds it ([backups](DEPLOYMENT.md#backups-and-restore)).
11. **Approve each live step separately:** staging deployment, live smoke tests with a spending limit, the deletion and restore drill, and admitting beta testers.
