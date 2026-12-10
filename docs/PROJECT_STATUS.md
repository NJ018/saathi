# Project status

Audited 8 December 2026 against `main` at source commit `01d282f`. Updated 10 December 2026 at `fe7a9f2`, after the backend foundation (`1ace40a`), conversation hardening (`5a4d501`), the Play Together game foundation with Tic-Tac-Toe (`43dcfc9`) and its opening-move fix (`fe7a9f2`). All four are on `origin/main`. Playable Ludo, match deletion and history paging were added on top the same day and are not yet committed.

## Verified in source

- A signed-in workspace with ten routes, persistent responsive navigation, email OTP onboarding, and account-scoped profile settings. Chats is the default.
- Nine registered personas with realistic portraits and separate history keys. Eligible companions open directly in Chats. Both backend chat routes, and listing and sharing Partner saved details, enforce the stored adult age threshold.
- Text chat, discrete voice notes, optional synthesized replies, session restoration, local chat history, account-scoped conversation checkpoints, and consent-gated saved details.
- Home, Memory Lane, Settings, and a browser-local Diary contain working features. Home’s mood check-in is local to the device. The full [feature matrix](FEATURES.md) lists the boundaries.
- Play Together has two real games with server-authoritative engines, four levels, saved and resumable matches, local reactions, optional table chat, and a real record and history. Tic-Tac-Toe is one against one. Ludo seats one to three companions, each with a level and playing style, and the server rolls every die. The other seven games, Group Chats, Mood Insights, and Relax Together include labelled previews. Voice Lounge is functional in voice-note mode. Real-time calling remains planned.
- Conversation hardening: client turn IDs with idempotent server replay, one turn at a time per thread (409 `turn_in_progress`), retry, Remove, and Stop waiting in Chats, automatic retry of busy and dropped requests, offline waiting, recovery of turns interrupted by a reload, temporary-chat context from the device, multi-turn prompt context (persona anchor, recent openings, tentative context trail, brief-message language continuity), more lenient parsing and review of natural replies, and per-turn metrics at `GET /internal/metrics`. Replies are not streamed. [Decisions](DECISIONS.md)
- Backend foundation: Alembic revisions `0001_baseline` and `0002_provider_usage_daily` (games added `0003_game_matches`), a shared error envelope with request IDs, metadata-only logging, size and rate limits, bounded provider timeouts and retries, persistent daily Groq and ElevenLabs budgets, `GET /usage`, and router/service/repository/schema layers for new features. Tic-Tac-Toe and Ludo are the previews converted to backend features so far.

## Verification results

| Check | Result |
| --- | --- |
| Frontend `npm test` | 130 passed on 10 December (105 at `fe7a9f2`). Game tests run against an in-memory fake `/games` server and cover opening matches under React StrictMode, retries, conflicts, pause and resume. The scripted preview's tests were replaced with tests of the real game. No Tic-Tac-Toe test changed. |
| Frontend `npm run build` | Passed, with output in a temporary directory (JavaScript 462 kB, 135 kB gzipped). |
| Backend `python -m pytest -p no:cacheprovider -q` | 656 passed on 10 December with `-W error` (430 at `fe7a9f2`, all unchanged and still passing). Tic-Tac-Toe has 54 engine and Minimax tests (including every reachable game against Hard, for both starting players), 18 reaction tests and 37 API tests. Ludo has 136 rules, dice and strategy tests, 54 API, concurrency and recovery tests, and 29 reaction tests. pytest is missing from `backend/.venv`, so the suite ran through `uv run --with pytest` without changing the venv. |
| Conversation scenarios | 112 synthetic multi-turn scenarios across all nine characters (58 English, 33 Hinglish, 21 Hindi; 5 fixed-pattern and 6 model-flagged crisis cases; 15 drafts the reviewer must reject and 3 natural replies it must keep) pass offline with a scripted model. The live run (`python -m eval.run --live --suite scenarios`) was not executed. |
| Migrations | Fresh, legacy pre-Alembic, idempotent rerun, downgrade, and baseline-refusal cases pass on SQLite, now through `0003_game_matches` and down to `0002` and `0001`. `alembic check` reports no model drift. On a scratch database, upgrade to `0003` and downgrade to `0002` (leaving only the earlier tables) both worked. The local development database is at `0003` with no drift. |
| Ludo in a browser | Headless Chrome against a scratch API and database, with real dice: four whole matches (two, three, four and four players) to a correct ranking; reload with a die waiting; the API killed and restarted mid-match; two tabs at once; pausing during an animation; keyboard only; watching after finishing first, then skipping to the result. Layout checked at 360, 390, 820 and 1,360 px, and dark mode. No console errors. |
| Ludo difficulty | 400 seeded two-player games per pairing. Hard beats Medium 62.5% and Easy 91.2% of the time, Medium beats Easy 84.8% and Beginner 85.0%, Easy beats Beginner 62.5%, and Hard against Hard is 48%. A whole two-player game takes 4–17 ms of computing. |
| Tic-Tac-Toe performance | Measured on this machine, in process. Minimax from an empty board: 8.3 ms cold, 0.004 ms cached (5,477 positions). `choose_move` p50/p95: Beginner 0.002/0.003 ms, Easy 0.029/0.043 ms, Medium 0.005/0.037 ms (max 2.8 ms, a cold cache), Hard 0.004/0.037 ms. API through TestClient on SQLite, p50/p95: create 3.1/3.7 ms, move with the companion's reply 3.7/4.2 ms, get match 2.4/2.8 ms, stats 2.1/2.2 ms, recent list 2.7/2.9 ms. Network and PostgreSQL latency are not included. |
| Live server smoke | Uvicorn on a scratch database: startup migration, `/health`, `/personas`, the 401 and 422 envelopes, `X-Request-ID`, CORS-exposed headers, and JSON access logs. On 10 December: `/internal/metrics` returned 401 without the token and a numbers-only snapshot with it, and unauthenticated `/chat` returned 401. The running local app (Vite and Uvicorn) has since stored finished Tic-Tac-Toe matches, including ones the companion opened after the fix, and answered table-chat turns. |
| Lint, static type checking, and CI | No dedicated lint/type-check command or checked-in CI workflow found for the active application. |
| Live provider and deployment checks | Not exercised. The suites don't validate live email delivery, provider credentials or timeouts, real-device recording, PostgreSQL connectivity, or PostgreSQL migrations and advisory locking. |

The audit used checked-in source, dependency manifests and lockfiles, Git history, and automated tests. Environment contents and stored user records were outside the audit.

## Incomplete and pending

| Area | State |
| --- | --- |
| Cloud chat history | Deferred. Keep visible conversation history in the browser and revisit cloud storage as the user base grows. [Decision record](DECISIONS.md) |
| Games and groups | Tic-Tac-Toe and Ludo are complete. Chess, Carrom and the other five games have no engine and stay labelled previews. Multi-agent group generation remains planned. Some manual checks and a quality review of table-chat replies are still to do. [Handoff](HANDOFF.md#pending-tasks) |
| Streaming replies | Not implemented by design: the crisis flag and checker apply to the complete reply. [Decision](DECISIONS.md) |
| Voice and relaxation | Streaming voice, relaxation audio and stories, timers, Pomodoro, and guided sessions remain planned. |
| Journal and mood | Diary CRUD is browser-local. Remote storage, mood history, and AI analysis remain planned. |
| Memory and settings | Editing saved details, explicitly saving favourite moments, account export and deletion, email changes, and notifications remain planned. |
| Operational coverage | Live OTP, text and voice provider smoke tests, production deployment checks, PostgreSQL migration verification, and browser end-to-end coverage remain open. The frontend doesn't yet show `GET /usage`. It shows `usage_limit_reached` as a non-retryable failure with the server's message. Live multi-turn evaluation has not been run. |

## Known bugs

None known in the code. [Limits and unverified areas](HANDOFF.md#known-bugs-and-unresolved-issues)

## Open risks

1. **Retention and deletion.** Clearing saved chats removes browser history. Checkpoint snapshots and saved details have separate lifecycles. There is no account-wide deletion, server chat export, or checkpoint retention job. Checkpoint state can include transcripts and inferred turn metadata. `provider_usage_daily` keeps per-account usage counts, with no content, for 90 days, and any future account deletion must include it. Game matches have no expiry (a four-player Ludo match stores about 960 moves), though the user can delete them one at a time, and account deletion must include the three game tables. Diary text and locally retained messages are readable in browser storage. [Storage details](DATABASE.md)
2. **Deployment and upgrades.** Alembic now versions application tables, and LangGraph still initializes its checkpoint schema. Back up and rehearse upgrades before changing production data. Rate limits are per process and reset on restart, so keep edge limits on public OTP routes. Without `--proxy-headers`, per-address limits see the proxy address. Daily budget defaults are placeholders; set the global values from the actual Groq and ElevenLabs plans. [Deployment setup](../README.md#public-deployment)
3. **Eligibility and safety.** Age is self-reported. Chat and Partner saved-detail listing and sharing enforce the saved age; deletion stays open to the owner. Preserve account isolation. Safety tests cover code paths with controlled inputs. Live model performance is unverified. [API contract](API.md)
4. **Turn coordination limits.** The overlapping-turn guard (also used by table chat) and metrics are per process. Game moves do not rely on it: their optimistic lock works across workers. A replay needs the answered message to still be in the bounded checkpoint list. Replays return text without audio. Temporary-chat retries generate a new reply. If the user stops waiting and later sends a different message, the model's context includes the reply they did not see. [Handoff](HANDOFF.md)
5. **Runtime dependencies and coverage.** Local test doubles do not establish SMTP or provider reliability. Browser microphone permission, secure-origin behavior, and production PostgreSQL need separate checks in their target environments. [Handoff](HANDOFF.md)
