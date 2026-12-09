# Development handoff

**Last updated 10 December 2026.** Working tree on top of `1ace40a` (the backend foundation), uncommitted. It completes and hardens individual conversations: turn IDs and idempotent retries, overlapping-turn protection, cancellation and recovery in the browser, temporary-chat context, multi-turn prompt context, Partner eligibility for saved details, gentler review of natural replies, metrics, and a 112-scenario evaluation suite. No schema change and no cloud chat sync. No preview feature has been converted.

## Start here

1. Read [AGENTS.md](../AGENTS.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md), then check `git status --short --branch` and the latest commit. This file records the last verified baseline.
2. Use `frontend/` and `backend/` for feature work. Find the relevant route and data flow in [ARCHITECTURE.md](ARCHITECTURE.md) or [API.md](API.md). Check [FEATURES.md](FEATURES.md) before assuming a screen is fully implemented.
3. Keep real environment values and user records out of inspection output. Review [DATABASE.md](DATABASE.md) before changing browser keys, account scoping, persona history identity, or data retention.
4. Read the root [local setup](../README.md#run-locally). At the audit, existing processes were listening on ports 5173 and 8000. Recheck listeners as needed. Backend startup applies Alembic migrations (`DB_AUTO_MIGRATE`), so use disposable stores for schema experiments. The next start against `backend/saathi.db` will add `alembic_version` and `provider_usage_daily`. A rehearsal on a copy kept every row.
5. For a new backend feature, follow the layout in [API conventions](API.md#response-conventions). Add the schema change as a reviewed Alembic revision ([workflow](DATABASE.md#migrations)) and get approval first. Reserve budget through `app.services.usage` before any new Groq or ElevenLabs call.

## Conversation hardening (10 December)

- **Backend.** [chat.py](../backend/app/api/chat.py) takes the thread guard, replays a repeated `turn_id`, then runs the turn and records metrics. New modules: [schemas/chat.py](../backend/app/schemas/chat.py) (`turn_id`, `history`, `replayed`), [services/turns.py](../backend/app/services/turns.py), [services/eligibility.py](../backend/app/services/eligibility.py), [services/metrics.py](../backend/app/services/metrics.py), and [api/internal.py](../backend/app/api/internal.py). Graph changes are in [context.py](../backend/app/graph/context.py) (language continuity, transcript helpers), [respond.py](../backend/app/graph/nodes/respond.py) (salvage parsing, prompt context, trail), [checker.py](../backend/app/graph/nodes/checker.py), and [safety.py](../backend/app/graph/nodes/safety.py) (crisis metadata tag). [memories.py](../backend/app/api/memories.py) and [db/memory.py](../backend/app/db/memory.py) enforce the Partner rule.
- **Frontend.** `run()` in [App.jsx](../frontend/src/App.jsx) owns turn IDs, attempts, automatic retries, cancellation, and reply placement. Pure rules live in [lib/turns.js](../frontend/src/lib/turns.js). [ChatWindow](../frontend/src/components/ChatWindow.jsx) adds Stop waiting and the slow note; [MessageBubble](../frontend/src/components/MessageBubble.jsx) shows sending and failed states with Retry and Remove. The typing row stays the only `role="status"` element in the message log, and its label stays "{name} is typing…" because tests depend on both.
- **Evaluation.** [eval/scenarios.py](../backend/eval/scenarios.py) holds 112 scenarios. [test_eval_scenarios.py](../backend/tests/test_eval_scenarios.py) runs them offline with a scripted model that follows the prompt's language direction.
- **Configuration.** Optional `METRICS_TOKEN` enables `GET /internal/metrics`. Optional `COST_GROQ_INPUT_PER_MILLION`, `COST_GROQ_OUTPUT_PER_MILLION`, `COST_GROQ_PER_VOICE_NOTE`, and `COST_ELEVENLABS_PER_THOUSAND_CHARACTERS` enable cost estimates. See [.env.example](../backend/.env.example). No other new settings.

## Validation baseline

- From `frontend/`, run `npm test` and `npm run build`. The 10 December run passed 86 tests and a production build (built to a temporary directory, leaving the tracked `dist/` alone).
- From `backend/` with the development dependencies available, run `python -m pytest -q`. The 10 December run passed 328 tests with temporary SQLite and mocked providers, also with `-W error`. A Uvicorn smoke on a scratch database checked startup, `/health`, `/internal/metrics` with and without the token, and unauthenticated `/chat`. `backend/.venv` has no pytest. Either run `python -m pip install -r requirements-dev.txt` or use `uv run --no-project --python .venv/bin/python --with 'pytest>=9.2' python -m pytest -q`. Alembic 1.20.1 was installed into the venv from the uv cache.
- For UI changes, verify desktop navigation, mobile list-to-chat and back, and signed-in deep links. For chat/auth changes, include account switches, legacy persona threads, partner eligibility, microphone cleanup, remember on/off, retries (same `turn_id`, no duplicate messages), Stop waiting, and reloads during a pending reply. Add tests for affected contracts when current coverage would miss a regression.
- Provider credentials, email delivery, live browsers/microphones, and deployed PostgreSQL were outside this test pass. The active packages have no separate lint or type-check scripts.

## Open gaps and next work

- **Conversation hardening follow-ups.**
  - Commit the working tree after review. The live multi-turn evaluation (`python -m eval.run --live --suite scenarios --limit 112`) has not been run. It uses Groq quota, so run it with the project owner's approval and review the replies by hand.
  - Known limits: the turn guard and metrics are per process. Replays return text only, without audio. A replay needs the answered message to still be among the last `HISTORY_MESSAGE_LIMIT` checkpoint messages. Temporary-chat retries generate a new reply. After **Stop waiting**, the server finishes the turn, and the next message's context includes a reply the user didn't see until they press Retry. A failed turn's message stays in the checkpoint until it is retried. **Remove** only clears it from the browser.
  - A shared lock (or a turn-receipt table, which needs schema approval) would remove the per-process and trimmed-history limits.
  - Show `GET /usage` in the UI if limits are tightened.
- **Foundation follow-ups** (committed in `1ace40a`).
  - Verify `python -m app.db.migrate` and the advisory lock against a disposable PostgreSQL database.
  - Set the global `USAGE_GLOBAL_*` budgets from the real provider plans.
  - Run Uvicorn with `--proxy-headers --forwarded-allow-ips=<proxy>` behind a proxy.
- **Known limits of the foundation.**
  - Rate-limit windows are per process.
  - A rare race can briefly exceed the token budget by one turn, because tokens are known only after the call.
  - Voice notes count when transcribed, even if the following turn is rejected.
  - AI notice timestamps are still process-local.
  - The existing `/memories` list keeps its array shape without pagination.
- **Preview conversion order.** Each preview needs an approved table design before it is built. Suggested order: Diary sync (privacy model first), then mood history, then explicit memory moments and editing, then game engines and saved matches, then group chats (multi-agent cost depends on the usage budgets).

- Keep browser-local chat history for the current release. Revisit cloud sync as the user base grows. The browser quota can limit saved voice history, and the chat screen already reports failed saves. [Storage decision](DECISIONS.md)
- If deployment is next, verify OTP delivery and session restoration at the target HTTPS origin. Check text and voice using authorized test accounts and confirm provider error behavior. Verify the PostgreSQL startup path against a disposable database before using it for real data.
- If privacy or data management is next, define the lifecycle for checkpoints, app records, and browser data separately. Decide what account-wide delete or export means before implementing it. Check behavior for previously saved Partner details when a profile changes eligibility.
- If a new feature is next, take the requested item from [FEATURES.md](FEATURES.md). Keep its preview labels until the underlying behavior is verified. Ludo currently uses a deterministic demo sequence. Future dice and move rules belong in a separate game module.
- Unfinished operational items include edge or shared (multi-worker) rate limiting, browser end-to-end coverage, and retention for checkpoint snapshots. Per-process rate limits and persistent daily provider budgets now exist. The notice cooldown is process-local and resets on restart. The audit did not find a failing regression in the existing suites.

Update this handoff after significant work. Record the source commit or working-tree state, what changed, actual validation, known bugs or unfinished tasks, and the next useful step. Update the other affected documents at the same time.
