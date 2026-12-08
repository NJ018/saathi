# Project status

Audited 8 December 2026 against `main` at source commit `01d282f`. The baseline working tree was clean. This audit updates project documentation only.

## Verified in source

- A signed-in workspace with ten routes, persistent responsive navigation, email OTP onboarding, and account-scoped profile settings. Chats is the default.
- Nine registered personas with realistic portraits and separate history keys. Eligible companions open directly in Chats. Both backend chat routes enforce the stored adult age threshold for Partner.
- Text chat, discrete voice notes, optional synthesized replies, session restoration, local chat history, account-scoped conversation checkpoints, and consent-gated saved details.
- Home, Memory Lane, Settings, and a browser-local Diary contain working features. Home’s mood check-in is local to the device. The full [feature matrix](FEATURES.md) lists the boundaries.
- Play Together and Ludo, Group Chats, Mood Insights, and Relax Together include labelled previews. Voice Lounge is functional in voice-note mode. Real-time calling remains planned.

## Verification results

| Check | Result |
| --- | --- |
| Frontend `npm test` | 67 passed. Covers routing, account isolation, chat, voice UI, Settings, and preview interactions. |
| Frontend `npm run build` | Passed with output in a temporary directory. |
| Backend `python -m pytest -p no:cacheprovider -q` | 143 passed using the installed environment, temporary SQLite, and mocked provider paths. |
| Lint, static type checking, and CI | No dedicated lint/type-check command or checked-in CI workflow found for the active application. |
| Live provider and deployment checks | Not exercised. Suite results do not validate live email delivery, provider credentials, real-device recording, or PostgreSQL connectivity. |

The audit used checked-in source, dependency manifests and lockfiles, Git history, and automated tests. Environment contents and stored user records were outside the audit.

## Incomplete and pending

| Area | State |
| --- | --- |
| Cloud chat history | Deferred. Keep visible conversation history in the browser and revisit cloud storage as the user base grows. [Decision record](DECISIONS.md) |
| Games and groups | Game rules, opponent behavior, match persistence, and multi-agent group generation remain planned. |
| Voice and relaxation | Streaming voice, relaxation audio and stories, timers, Pomodoro, and guided sessions remain planned. |
| Journal and mood | Diary CRUD is browser-local. Remote storage, mood history, and AI analysis remain planned. |
| Memory and settings | Editing saved details, explicitly saving favourite moments, account export and deletion, email changes, and notifications remain planned. |
| Operational coverage | Live OTP, text and voice provider smoke tests, production deployment checks, PostgreSQL upgrade verification, and browser end-to-end coverage remain open. |

## Open risks

1. **Retention and deletion.** Clearing saved chats removes browser history. Checkpoint snapshots and saved details have separate lifecycles. There is no account-wide deletion, server chat export, or checkpoint retention job. Checkpoint state can include transcripts and inferred turn metadata. Diary text and locally retained messages are readable in browser storage. [Storage details](DATABASE.md)
2. **Deployment and upgrades.** The app owns startup DDL for application tables and LangGraph initializes its checkpoint schema. Use representative backups and verify upgrades before changing production data. Define edge request limits before broadening public access. The app has no dedicated OTP/chat rate limiter or explicit per-turn text/audio size policy. [Deployment setup](../README.md#public-deployment)
3. **Eligibility and safety.** Age is self-reported. Chat routes enforce the saved age while saved-detail management is scoped by account and persona without the chat age check. Preserve account isolation and verify the intended behavior before changing what a previously eligible user can manage. Safety tests cover code paths with controlled inputs. Live model performance is unverified. [API contract](API.md)
4. **Runtime dependencies and coverage.** Local test doubles do not establish SMTP or provider reliability. Browser microphone permission, secure-origin behavior, and production PostgreSQL need separate checks in their target environments. [Handoff](HANDOFF.md)
