# Development changelog

This is a selective summary of checked-in Git history. Commit IDs refer to the source baseline and its ancestors. The feature labels below reflect the implementation rather than the original commit subject where the two differ.

## Unreleased

- **Table talk allowance (2026-12-10, not yet committed).** A match now allows 50 messages instead of 20 (`GAMES_CHAT_PER_MATCH`), and the app no longer shows how many are left or mentions the daily limit. Once they are used up, the message box says to start a new match. The API is unchanged.
- **Continuous integration (2026-12-10, `ea651cc`).** Added a GitHub Actions workflow that runs the frontend tests and build, and the backend tests, as two separate checks on pull requests into `main`, pushes to `main`, and by hand. It uses no secrets, a read-only token and actions pinned to commits. Backend tests now ignore credentials and databases from `backend/.env` and fail if they try to use the network. [CI guide](CI.md)
- **Fixed: frontend tests that sometimes failed on a busy machine (2026-12-10, `ea651cc`).** At least nine interaction tests could run their next line before React had finished the last update. They now wait for it. Tests that record a companion's turn start recording before it begins, and the Ludo speed test checks the durations requested rather than the clock.

- **Ludo dice and turn pacing (2026-12-10, `1eba474`).** Each player at a Ludo table has their own die on their seat card, and the user rolls by pressing theirs; the "The roll" panel is gone. Companions' saved turns now play out one at a time: ready, roll, number, thinking (only with a choice to make), token, outcome. Each companion has their own pace, and a Speed menu (Relaxed, Normal, Fast) is kept on the device. Table talk lines appear with the step they are about. Reduced motion shows the same turns without movement, where before it jumped to the end. Added 81 reaction lines for three new moments, and a companion no longer makes the same small remark twice running. API additions: `reaction.seq`, and `choices` on a roll's `action`. Rules, dice, companion play and Tic-Tac-Toe are unchanged, and there is no migration.

- **Playable Ludo (2026-12-10, `475f74c`).** Replaced the scripted preview with a real game for the user and one to three companions. Added a pure rules engine (rules version 1), server-rolled dice, four levels set per companion, nine playing styles, 432 local reaction lines in three languages, final rankings and statistics. Matches save after every roll and token move and use the existing game tables, endpoints, version checks and idempotency keys, with no migration. `POST /games/matches` accepts `opponents` and `colour`, moves accept a roll or a token, and responses add `seat`, `companion` and `companions` fields; existing Tic-Tac-Toe requests work as before. The frontend adds the match screen, animated dice and tokens, the result screen and a Ludo record, and removes the Preview label. Preview-only components and their tests were removed.
- **Match deletion and history paging (2026-12-10, `475f74c`).** Added `DELETE /games/matches/{id}`, which removes a match with its seats and moves. Recently played and Saved matches have a delete button with a confirmation, show the day of each match, and load five more at a time.
- **Fixed:** the history lists stretched Tic-Tac-Toe's thumbnail.
- **Fixed in Ludo before release:** an empty seat's yard showed the grid through it, and the history lists stretched Ludo's thumbnail.

- **Documentation handoff (2026-12-10).** Rewrote the handoff for a fresh session. Corrected project status, the decisions table, the next migration number and the game request rules, and recorded that the development database's upgrade to 0003 was rehearsed on a copy.

- **Fixed: the companion never opened a Tic-Tac-Toe match (2026-12-10, `fe7a9f2`).** In development, React StrictMode remounts each new match screen. The remount cancelled the companion's opening request, and the once-per-version guard blocked a second one. The match screen no longer cancels requests it has sent. The interaction tests' `fetch` now rejects cancelled requests as a browser does; ignoring cancellation had hidden the bug.

- **Play Together game foundation and Tic-Tac-Toe (2026-12-10, `43dcfc9`).** Added a reusable engine protocol, a from-scratch memoized Minimax, four difficulty levels (Hard verified unbeatable), companion play styles and 486 local reactions in English, Hinglish and Hindi. Added Alembic revision `0003_game_matches` (three tables) and `/games` endpoints for the catalogue, matches, moves, the companion's move, pause, resume, abandon, restart, history, statistics and optional table chat. Matches use optimistic locking (409 with the latest match), `request_id`/`action_id` idempotency and server-side validation; request bodies with extra fields are refused. The frontend replaces the sample "Recently played" and "Saved matches" lists with real data, adds the record card, the match screen and difficulty and first-player setup, and labels the remaining games as previews. The chat shortcut now reads "Play games with {name}". New settings `GAMES_CHAT_ENABLED` and `GAMES_CHAT_PER_MATCH`. `AppError` accepts extra body fields, and `chat.run_turn` accepts read-only game context.
- Updated the Play Together interaction tests for the real history sections, and the migration tests for the new head revision.

- **Conversation hardening (2026-12-10, `5a4d501`).** Turns carry a client `turn_id`. Retries are answered from the checkpoint (`replayed`) without a second generation, and overlapping turns in one thread get 409 `turn_in_progress`. Temporary chats send recent device-side history as untrusted context. Listing and sharing Partner saved details require an adult profile, and minors' retrieval skips shared Partner details. The prompt adds a persona anchor, recent openings and questions, a tentative three-turn context trail, and brief-message continuity. Language detection carries over brief messages. Malformed metadata no longer discards a valid reply. The checker keeps specific replies that contain stock phrases and negated advice, and the question rule now checks how replies end. Added a Hinglish human-identity rule. Added per-turn metrics, `chat_turn` log events, and token-protected `GET /internal/metrics` with configurable cost estimates. In the frontend: failed messages with Retry and Remove, Stop waiting, automatic retry of busy and dropped requests, offline waiting, interrupted-turn recovery after reload, a 150-second client timeout, and a slow-reply note. Added 112 multi-turn evaluation scenarios across the nine characters, run offline in pytest and live with `--suite scenarios`. Decided against streaming text replies.
- Updated the response-keys contract test for the additive `replayed` field.

- **Backend foundation (2026-12-09, `1ace40a`).** Added Alembic with an idempotent baseline and the `provider_usage_daily` table. Startup now migrates instead of running ad hoc DDL. Added a JSON error envelope (`detail`, `code`, `request_id`) that omits submitted values from validation errors, `X-Request-ID`, and a CORS-readable 500 boundary. Added metadata-only JSON logging with redaction, body and message size limits, and per-process rate limits on OTP, chat, voice, and account writes. Added bounded provider timeouts and retries, with 504 for Groq timeouts. Daily Groq and ElevenLabs budgets are now persistent and per account and for all accounts, and are refunded on failure. A spent speech budget falls back to text, and crisis replies bypass the chat budget. Also added `GET /usage`, cursor pagination helpers, router/service/repository/schema packages, and `getUsage` plus error `code`, `requestId`, and `retryAfter` in the frontend client.
- Pinned SQL and HTTP client loggers to WARNING because `aiosqlite` DEBUG output included checkpointed message text.
- Updated two existing backend tests for the additive error fields and the new ElevenLabs timeout and retry arguments, and closed a test SQLite connection.
- Established a repository audit, standing development rules, system documentation, and a handoff.
- Verified 67 frontend tests, 143 backend tests, and the frontend production build at source baseline `01d282f`.

## 2026-12-08

- Added account profile onboarding, direct chat entry, and the shared responsive workspace (`2a69644`, `4ead4ad`).
- Added personalized Home and browser-local daily mood check-in, then refined individual chat navigation, previews, unread state, message layout, and voice controls (`f2b7b5c`, `e28edb9`).
- Added Play Together and the scripted Ludo match preview (`ad1bab8`, `b0a8c39`).
- Added Voice Lounge for recording and playing voice notes in the existing companion conversation (`0b659d5`).
- Added labelled Group Chats previews, a local Diary editor, and Mood Insights with sample records (`4558455`, `e260093`, `f6c5a1d`).
- Added live saved-detail management in Memory Lane, Relax Together activity previews, and the Settings dashboard with history and appearance controls (`8d99803`, `b00abbe`, `01d282f`).

## 2026-12-07

- Expanded companion prompts and safety/review behavior, improved provider failure handling, and added backward-compatible database startup handling (`aa845e1`, `bfb6436`, `414791e`).
- Added consent-based saved details, companion portraits, and email OTP accounts (`5b4dffa`, `3c0a766`, `e220e0a`).

## 2026-12-06

- Added the application schema, chat route contracts, and initial model integration (`05233de`, `f506f65`, `75e55fd`).
