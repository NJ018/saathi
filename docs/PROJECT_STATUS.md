# Project status

Audited 8 December 2026 against `main` at source commit `01d282f`. Updated 9 December 2026 for the backend foundation (committed as `1ace40a`), and 10 December 2026 for the conversation hardening (committed as `5a4d501`) and the uncommitted Play Together game foundation with Tic-Tac-Toe on top of it.

## Verified in source

- A signed-in workspace with ten routes, persistent responsive navigation, email OTP onboarding, and account-scoped profile settings. Chats is the default.
- Nine registered personas with realistic portraits and separate history keys. Eligible companions open directly in Chats. Both backend chat routes, and listing and sharing Partner saved details, enforce the stored adult age threshold.
- Text chat, discrete voice notes, optional synthesized replies, session restoration, local chat history, account-scoped conversation checkpoints, and consent-gated saved details.
- Home, Memory Lane, Settings, and a browser-local Diary contain working features. Home’s mood check-in is local to the device. The full [feature matrix](FEATURES.md) lists the boundaries.
- Play Together has one real game, Tic-Tac-Toe: server-authoritative engine, Minimax opponent at four levels, saved and resumable matches, local reactions, optional table chat, and a real record and history. Ludo and the other games, Group Chats, Mood Insights, and Relax Together include labelled previews. Voice Lounge is functional in voice-note mode. Real-time calling remains planned.
- Conversation hardening: client turn IDs with idempotent server replay, one turn at a time per thread (409 `turn_in_progress`), retry, Remove, and Stop waiting in Chats, automatic retry of busy and dropped requests, offline waiting, recovery of turns interrupted by a reload, temporary-chat context from the device, multi-turn prompt context (persona anchor, recent openings, tentative context trail, brief-message language continuity), more lenient parsing and review of natural replies, and per-turn metrics at `GET /internal/metrics`. Replies are not streamed. [Decisions](DECISIONS.md)
- Backend foundation: Alembic revisions `0001_baseline` and `0002_provider_usage_daily`, a shared error envelope with request IDs, metadata-only logging, size and rate limits, bounded provider timeouts and retries, persistent daily Groq and ElevenLabs budgets, `GET /usage`, and router/service/repository/schema layers for new features. Tic-Tac-Toe is the first preview converted to a backend feature.

## Verification results

| Check | Result |
| --- | --- |
| Frontend `npm test` | 105 passed on 10 December after the game work (86 before, plus 9 Tic-Tac-Toe helper and client tests and 10 game interaction tests against an in-memory fake `/games` server). |
| Frontend `npm run build` | Passed with output in a temporary directory. |
| Backend `python -m pytest -p no:cacheprovider -q` | 430 passed on 10 December after the game work, also with `-W error`: 328 before, plus 54 engine and Minimax tests (including every reachable game against Hard, for both starting players), 18 reaction tests and 30 API tests. Earlier: 328 passed on 10 December (168 before, plus 32 turn and isolation tests, 113 scenario tests, and 15 reviewer, language, and parser tests), also with `-W error`. pytest is missing from `backend/.venv`, so the suite ran through `uv run --with pytest` without changing the venv. |
| Conversation scenarios | 112 synthetic multi-turn scenarios across all nine characters (58 English, 33 Hinglish, 21 Hindi; 5 fixed-pattern and 6 model-flagged crisis cases; 15 drafts the reviewer must reject and 3 natural replies it must keep) pass offline with a scripted model. The live run (`python -m eval.run --live --suite scenarios`) was not executed. |
| Migrations | Fresh, legacy pre-Alembic, idempotent rerun, downgrade, and baseline-refusal cases pass on SQLite, now through `0003_game_matches` and down to `0002` and `0001`. `alembic check` reports no model drift. On a scratch database, upgrade to `0003` and downgrade to `0002` (leaving only the earlier tables) both worked. A scratch copy of the local development database upgraded with every row count unchanged before revision 0003; revision 0003 has not been applied to a copy of it. |
| Game performance | Measured on this machine, in process. Minimax from an empty board: 8.3 ms cold, 0.004 ms cached (5,477 positions). `choose_move` p50/p95: Beginner 0.002/0.003 ms, Easy 0.029/0.043 ms, Medium 0.005/0.037 ms (max 2.8 ms, a cold cache), Hard 0.004/0.037 ms. API through TestClient on SQLite, p50/p95: create 3.1/3.7 ms, move with the companion's reply 3.7/4.2 ms, get match 2.4/2.8 ms, stats 2.1/2.2 ms, recent list 2.7/2.9 ms. Network and PostgreSQL latency are not included. |
| Live server smoke | Uvicorn on a scratch database: startup migration, `/health`, `/personas`, the 401 and 422 envelopes, `X-Request-ID`, CORS-exposed headers, and JSON access logs. On 10 December: `/internal/metrics` returned 401 without the token and a numbers-only snapshot with it, and unauthenticated `/chat` returned 401. |
| Lint, static type checking, and CI | No dedicated lint/type-check command or checked-in CI workflow found for the active application. |
| Live provider and deployment checks | Not exercised. The suites don't validate live email delivery, provider credentials or timeouts, real-device recording, PostgreSQL connectivity, or PostgreSQL migrations and advisory locking. |

The audit used checked-in source, dependency manifests and lockfiles, Git history, and automated tests. Environment contents and stored user records were outside the audit.

## Incomplete and pending

| Area | State |
| --- | --- |
| Cloud chat history | Deferred. Keep visible conversation history in the browser and revisit cloud storage as the user base grows. [Decision record](DECISIONS.md) |
| Games and groups | Tic-Tac-Toe is complete. Ludo, Chess, Carrom and the other six games have no engine and stay labelled previews. Multi-agent group generation remains planned. Table chat with a real model, the Uvicorn server and a real browser were not exercised for games. |
| Streaming replies | Not implemented by design: the crisis flag and checker apply to the complete reply. [Decision](DECISIONS.md) |
| Voice and relaxation | Streaming voice, relaxation audio and stories, timers, Pomodoro, and guided sessions remain planned. |
| Journal and mood | Diary CRUD is browser-local. Remote storage, mood history, and AI analysis remain planned. |
| Memory and settings | Editing saved details, explicitly saving favourite moments, account export and deletion, email changes, and notifications remain planned. |
| Operational coverage | Live OTP, text and voice provider smoke tests, production deployment checks, PostgreSQL migration verification, and browser end-to-end coverage remain open. The frontend doesn't yet show `GET /usage`. It shows `usage_limit_reached` as a non-retryable failure with the server's message. Live multi-turn evaluation has not been run. |

## Open risks

1. **Retention and deletion.** Clearing saved chats removes browser history. Checkpoint snapshots and saved details have separate lifecycles. There is no account-wide deletion, server chat export, or checkpoint retention job. Checkpoint state can include transcripts and inferred turn metadata. `provider_usage_daily` keeps per-account usage counts, with no content, for 90 days, and any future account deletion must include it. Game matches and moves have no expiry or delete endpoint yet, and account deletion must include the three game tables. Diary text and locally retained messages are readable in browser storage. [Storage details](DATABASE.md)
2. **Deployment and upgrades.** Alembic now versions application tables, and LangGraph still initializes its checkpoint schema. Back up and rehearse upgrades before changing production data. Rate limits are per process and reset on restart, so keep edge limits on public OTP routes. Without `--proxy-headers`, per-address limits see the proxy address. Daily budget defaults are placeholders; set the global values from the actual Groq and ElevenLabs plans. [Deployment setup](../README.md#public-deployment)
3. **Eligibility and safety.** Age is self-reported. Chat and Partner saved-detail listing and sharing enforce the saved age; deletion stays open to the owner. Preserve account isolation. Safety tests cover code paths with controlled inputs. Live model performance is unverified. [API contract](API.md)
4. **Turn coordination limits.** The overlapping-turn guard (also used by table chat) and metrics are per process. Game moves do not rely on it: their optimistic lock works across workers. A replay needs the answered message to still be in the bounded checkpoint list. Replays return text without audio. Temporary-chat retries generate a new reply. If the user stops waiting and later sends a different message, the model's context includes the reply they did not see. [Handoff](HANDOFF.md)
5. **Runtime dependencies and coverage.** Local test doubles do not establish SMTP or provider reliability. Browser microphone permission, secure-origin behavior, and production PostgreSQL need separate checks in their target environments. [Handoff](HANDOFF.md)
