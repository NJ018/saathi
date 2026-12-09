# Project status

Audited 8 December 2026 against `main` at source commit `01d282f`. Updated 9 December 2026 for the uncommitted backend foundation on top of `5a648f2`: migrations, error envelope, logging, request limits, and provider budgets.

## Verified in source

- A signed-in workspace with ten routes, persistent responsive navigation, email OTP onboarding, and account-scoped profile settings. Chats is the default.
- Nine registered personas with realistic portraits and separate history keys. Eligible companions open directly in Chats. Both backend chat routes enforce the stored adult age threshold for Partner.
- Text chat, discrete voice notes, optional synthesized replies, session restoration, local chat history, account-scoped conversation checkpoints, and consent-gated saved details.
- Home, Memory Lane, Settings, and a browser-local Diary contain working features. Home’s mood check-in is local to the device. The full [feature matrix](FEATURES.md) lists the boundaries.
- Play Together and Ludo, Group Chats, Mood Insights, and Relax Together include labelled previews. Voice Lounge is functional in voice-note mode. Real-time calling remains planned.
- Backend foundation: Alembic revisions `0001_baseline` and `0002_provider_usage_daily`, a shared error envelope with request IDs, metadata-only logging, size and rate limits, bounded provider timeouts and retries, persistent daily Groq and ElevenLabs budgets, `GET /usage`, and router/service/repository/schema layers for new features. No preview has been converted to a backend feature yet.

## Verification results

| Check | Result |
| --- | --- |
| Frontend `npm test` | 69 passed (67 before the foundation work, plus 2 client tests). |
| Frontend `npm run build` | Passed with output in a temporary directory. |
| Backend `python -m pytest -p no:cacheprovider -q` | 168 passed (143 before, plus 25 foundation tests), with no warnings. pytest is missing from `backend/.venv`, so the suite ran through `uv run --with pytest` without changing the venv. |
| Migrations | Fresh, legacy pre-Alembic, idempotent rerun, downgrade, and baseline-refusal cases pass on SQLite. `alembic check` reports no model drift. A scratch copy of the local development database upgraded with every row count unchanged. |
| Live server smoke | Uvicorn on a scratch database: startup migration, `/health`, `/personas`, the 401 and 422 envelopes, `X-Request-ID`, CORS-exposed headers, and JSON access logs. |
| Lint, static type checking, and CI | No dedicated lint/type-check command or checked-in CI workflow found for the active application. |
| Live provider and deployment checks | Not exercised. The suites don't validate live email delivery, provider credentials or timeouts, real-device recording, PostgreSQL connectivity, or PostgreSQL migrations and advisory locking. |

The audit used checked-in source, dependency manifests and lockfiles, Git history, and automated tests. Environment contents and stored user records were outside the audit.

## Incomplete and pending

| Area | State |
| --- | --- |
| Cloud chat history | Deferred. Keep visible conversation history in the browser and revisit cloud storage as the user base grows. [Decision record](DECISIONS.md) |
| Games and groups | Game rules, opponent behavior, match persistence, and multi-agent group generation remain planned. |
| Voice and relaxation | Streaming voice, relaxation audio and stories, timers, Pomodoro, and guided sessions remain planned. |
| Journal and mood | Diary CRUD is browser-local. Remote storage, mood history, and AI analysis remain planned. |
| Memory and settings | Editing saved details, explicitly saving favourite moments, account export and deletion, email changes, and notifications remain planned. |
| Operational coverage | Live OTP, text and voice provider smoke tests, production deployment checks, PostgreSQL migration verification, and browser end-to-end coverage remain open. The frontend doesn't yet show `GET /usage` or tailor messages for `usage_limit_reached`, though it already displays the server's `detail`. |

## Open risks

1. **Retention and deletion.** Clearing saved chats removes browser history. Checkpoint snapshots and saved details have separate lifecycles. There is no account-wide deletion, server chat export, or checkpoint retention job. Checkpoint state can include transcripts and inferred turn metadata. `provider_usage_daily` keeps per-account usage counts, with no content, for 90 days, and any future account deletion must include it. Diary text and locally retained messages are readable in browser storage. [Storage details](DATABASE.md)
2. **Deployment and upgrades.** Alembic now versions application tables, and LangGraph still initializes its checkpoint schema. Back up and rehearse upgrades before changing production data. Rate limits are per process and reset on restart, so keep edge limits on public OTP routes. Without `--proxy-headers`, per-address limits see the proxy address. Daily budget defaults are placeholders; set the global values from the actual Groq and ElevenLabs plans. [Deployment setup](../README.md#public-deployment)
3. **Eligibility and safety.** Age is self-reported. Chat routes enforce the saved age while saved-detail management is scoped by account and persona without the chat age check. Preserve account isolation and verify the intended behavior before changing what a previously eligible user can manage. Safety tests cover code paths with controlled inputs. Live model performance is unverified. [API contract](API.md)
4. **Runtime dependencies and coverage.** Local test doubles do not establish SMTP or provider reliability. Browser microphone permission, secure-origin behavior, and production PostgreSQL need separate checks in their target environments. [Handoff](HANDOFF.md)
