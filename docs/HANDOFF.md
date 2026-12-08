# Development handoff

**Last updated 8 December 2026.** Verified application source baseline `01d282f`. The latest update records the decision to keep visible chat history in the browser for now.

## Start here

1. Read [AGENTS.md](../AGENTS.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md), then check `git status --short --branch` and the latest commit. This file records the last verified baseline.
2. Use `frontend/` and `backend/` for feature work. Find the relevant route and data flow in [ARCHITECTURE.md](ARCHITECTURE.md) or [API.md](API.md). Check [FEATURES.md](FEATURES.md) before assuming a screen is fully implemented.
3. Keep real environment values and user records out of inspection output. Review [DATABASE.md](DATABASE.md) before changing browser keys, account scoping, persona history identity, or data retention.
4. Read the root [local setup](../README.md#run-locally). At the audit, existing processes were listening on ports 5173 and 8000. Recheck listeners as needed. Backend startup runs schema initialization, so use disposable stores for schema experiments.

## Validation baseline

- From `frontend/`, run `npm test` and `npm run build`. The audit passed 67 tests and a production build.
- From `backend/` with the development dependencies available, run `python -m pytest -q`. The audit passed 143 tests with temporary SQLite and mocked external providers.
- For UI changes, verify desktop navigation, mobile list-to-chat and back, and signed-in deep links. For chat/auth changes, include account switches, legacy persona threads, partner eligibility, microphone cleanup, and remember on/off. Add tests for affected contracts when current coverage would miss a regression.
- Provider credentials, email delivery, live browsers/microphones, and deployed PostgreSQL were outside this test pass. The active packages have no separate lint or type-check scripts.

## Open gaps and next work

- Keep browser-local chat history for the current release. Revisit cloud sync as the user base grows. The browser quota can limit saved voice history, and the chat screen already reports failed saves. [Storage decision](DECISIONS.md)
- If deployment is next, verify OTP delivery and session restoration at the target HTTPS origin. Check text and voice using authorized test accounts and confirm provider error behavior. Verify the PostgreSQL startup path against a disposable database before using it for real data.
- If privacy or data management is next, define the lifecycle for checkpoints, app records, and browser data separately. Decide what account-wide delete or export means before implementing it. Check behavior for previously saved Partner details when a profile changes eligibility.
- If a new feature is next, take the requested item from [FEATURES.md](FEATURES.md). Keep its preview labels until the underlying behavior is verified. Ludo currently uses a deterministic demo sequence. Future dice and move rules belong in a separate game module.
- Unfinished operational items include request limits, browser end-to-end coverage, and retention for checkpoint snapshots. The notice cooldown is process-local and resets on restart. The audit did not find a failing regression in the existing suites.

Update this handoff after significant work. Record the source commit or working-tree state, what changed, actual validation, known bugs or unfinished tasks, and the next useful step. Update the other affected documents at the same time.
