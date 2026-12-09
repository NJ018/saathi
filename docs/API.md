# API and integrations

The active service is [`app.main:app`](../backend/app/main.py). FastAPI exposes interactive docs at `/docs` and OpenAPI at `/openapi.json`. The frontend uses [one API client](../frontend/src/api/client.js) with `credentials: "include"` and `VITE_API_URL` (defaults to `http://localhost:8000`). Public deployment can use `/api` on the same HTTPS origin and strip that prefix before forwarding.

## Routes

| Method and path | Authentication | Contract |
| --- | --- | --- |
| `GET /health` | Public | Returns `{"ok":true}` as a liveness response. |
| `GET /personas` | Public | Lists categories and all nine characters with IDs, labels, roles, image names, greetings, adult-only category flags, and voice capability fields. The catalog has no provider voice IDs. |
| `POST /auth/request-code` | Allowed Origin | JSON `{email}`. Requests a Supabase email OTP and returns `{ok:true}`. |
| `POST /auth/verify-code` | Allowed Origin | JSON `{email,code}`. Code is a string of 6–10 digits. Sets a Saathi session cookie and returns `{id,email}`. |
| `GET /auth/me` | Session | Returns `{id,email}` or 401. |
| `POST /auth/logout` | Session, allowed Origin | Revokes the current session, clears its cookie, and returns `{ok:true}`. |
| `GET /profile` | Session | Returns the signed-in profile or `null` if it has not been created. |
| `PUT /profile` | Session, allowed Origin | Full profile upsert. Returns updated profile fields. |
| `POST /chat` | Session, allowed Origin | Send a text turn as JSON. |
| `POST /chat/voice` | Session, allowed Origin | Send a discrete audio note as multipart form data. |
| `GET /memories?persona=<key>` | Session | Lists unexpired details saved by that companion for the current account. Each has `id`, `kind`, `quote`, `shared`, and `created_at`. Partner scopes (`partner`, `kiara`, `aditya`) return 403 unless the saved profile is 18 or older. |
| `DELETE /memories` | Session, allowed Origin | JSON `{persona}`. Deletes all details saved by that companion for the account. Returns `{ok:true}`. |
| `DELETE /memories/{id}` | Session, allowed Origin | JSON `{persona}`. Deletes the scoped item or returns 404. Returns `{ok:true}` on success. |
| `PUT /memories/{id}/sharing` | Session, allowed Origin | JSON `{persona,shared}`. Updates sharing on the scoped unexpired detail and returns `{shared}` or 404. Partner scopes need an adult profile (403). Deleting is always allowed. |
| `GET /internal/metrics` | Bearer `METRICS_TOKEN` | Operator metrics for this process: turn outcomes, latency (p50/p95/max of the last 500 turns), model calls, checker retries, replays, 409 conflicts, fallbacks and fallback rate, repaired outputs, crisis replies, input/output tokens, voice notes, spoken characters, and estimated cost. Numbers only, never content. Returns 404 when `METRICS_TOKEN` is unset and 401 for a missing or wrong token. Hidden from the OpenAPI schema. [Metrics](../backend/app/services/metrics.py) |
| `GET /games` | Session | Playable games: `[{key, name, player_counts, levels:[{key,label,description}], default_level, first_player}]`. Only `tic-tac-toe` today. `GET /games/{game}` returns one entry or 404. |
| `GET /games/stats?game=tic-tac-toe` | Session | `{game, completed, wins, losses, draws, win_rate, abandoned, in_progress, by_companion, by_difficulty, favourite_companion}`. Counts come from completed matches only. `win_rate` is null before the first one. |
| `GET /games/matches?view=saved\|recent&game=&limit=&cursor=` | Session | `{items, next_cursor}` of match summaries, newest first. `saved` is active or paused matches; `recent` is completed or abandoned ones. |
| `POST /games/matches` | Session, allowed Origin | `{game, companion, difficulty, first: human\|companion\|random, request_id}`. 201 with the match. A repeated `request_id` returns the same match with `replayed: true`. |
| `GET /games/matches/{id}` | Session | The match. Another account's ID returns 404. |
| `POST /games/matches/{id}/moves` | Session, allowed Origin | `{action:{cell:0-8}, version, action_id}`. Applies the move and the companion's reply. A repeated `action_id` replays. |
| `POST /games/matches/{id}/companion-move` | Session, allowed Origin | `{version}`. Makes the companion's move when it is the companion's turn (it starts, or a reply was interrupted). An older `version` replays the current match. |
| `POST /games/matches/{id}/pause`, `/resume`, `/abandon` | Session, allowed Origin | No body. Changes status; repeating the same change replays. Resume re-checks companion eligibility. |
| `POST /games/matches/{id}/restart` | Session, allowed Origin | `{request_id, first: human\|companion\|random\|alternate (default), difficulty?}`. Abandons an unfinished match and returns a new one (201) with `previous_match_id`. |
| `POST /games/matches/{id}/chat` | Session, allowed Origin | `{message, turn_id, history}` (history as for temporary chats). `{reply, crisis, ai_notice, remaining}`. The only game route that calls the model. |
| `GET /usage` | Session | The account's provider usage for the current UTC day: `{date, resets_at, limits_enabled, meters:[{provider, metric, used, limit, remaining}]}`. Metrics are `chat_turns`, `chat_tokens`, `voice_notes`, and `tts_characters`. A `null` limit means unlimited. Totals across accounts are not returned. |

Session identity comes from the cookie. The optional `X-Saathi-Account` header detects a different account in another tab. A mismatch returns 401. Protected writes and OTP routes require an Origin in `CORS_ORIGINS`. Auth, profile, chat, memory, games, usage, and internal responses use `Cache-Control: no-store`. The default cookie is Secure, HttpOnly, SameSite=Lax, Path=/, and named `__Host-saathi_session`. With the local-development setting `AUTH_COOKIE_SECURE=false`, the cookie is named `saathi_session`. Session lifetime defaults to 30 days and can be configured between 1 and 90. [Auth implementation](../backend/app/api/auth.py)

## Response conventions

Use these conventions for new routers as well as the existing ones.

- **Errors.** Every error is JSON with a readable string `detail`, a stable `code`, and `request_id`, for example `{"detail":"Sign in to continue.","code":"unauthenticated","request_id":"…"}`. Validation errors (422, `validation_error`) add `errors:[{field,message,type}]` and summarize the first one in `detail`. They never echo submitted values. Unexpected failures return 500 `internal_error` with CORS headers. [Error handlers](../backend/app/core/errors.py)
- **Codes.** Status-derived: `bad_request`, `unauthenticated`, `forbidden`, `not_found`, `conflict`, `payload_too_large`, `validation_error`, `rate_limited`, `internal_error`, `service_unavailable`. Specific: `turn_in_progress` (409, with `Retry-After: 2`), the game codes listed under [game contracts](#game-contracts), `usage_limit_reached` (429), `message_too_long` (400), `invalid_cursor` (400), and provider failures `provider_auth_failed`, `provider_unavailable`, `provider_error` (502), `provider_quota` (503), and `provider_timeout` (504). The provider messages are unchanged.
- **Request IDs.** Every response has `X-Request-ID`. A client-supplied value of 8–64 safe characters is reused. CORS exposes `X-Request-ID` and `Retry-After`. The frontend client attaches `status`, `code`, `requestId`, and `retryAfter` to thrown errors.
- **Success bodies.** Resources are returned directly. Actions without a resource return `{ok:true}`. Existing list routes keep their array shape. New list routes return `{items, next_cursor}` and accept `limit` (1–100, default 20) and an opaque `cursor`. Repeat the request with `cursor=next_cursor` until it is `null`. Scope list statements to the account before calling the [keyset paginator](../backend/app/core/pagination.py).
- **Layout for new features.** Add the router in `app/api/`, its Pydantic models in `app/schemas/`, logic in `app/services/`, queries in `app/repositories/`, and tables in `app/db/models.py` with an Alembic revision. Take `SignedInAccount` and `DbSession` from [deps.py](../backend/app/api/deps.py), and pass `account.id` into every private query.

## Request and usage limits

| Limit | Default | Response |
| --- | --- | --- |
| JSON or form body | `MAX_REQUEST_BYTES` 1 MiB | 413 `payload_too_large` |
| Voice note upload | `MAX_AUDIO_BYTES` 10 MiB | 413 `payload_too_large` |
| Chat message | `MAX_MESSAGE_CHARS` 12,000 characters (matches the composer), not blank | 422 |
| `persona` / `conversation_id` | 64 / 200 characters | 422 |
| `turn_id` | Empty, or 8–64 letters, digits, `_` or `-` | 422 |
| `history` (temporary chats) | At most 24 items of `{role: user\|assistant, text}`, each 1–2,000 characters. The server keeps the newest turns within 6,000 characters. | 422 |
| Turns per conversation | One at a time per thread, in each process | 409 `turn_in_progress` with `Retry-After: 2` |
| Per-process rate limits | OTP request 30/hour per address and 5/hour per email. Verify 60/hour per address and 10/hour per email. Chat 30/minute and voice 12/minute per account. Profile and memory writes 120/minute per account. | 429 `rate_limited` with `Retry-After` |
| Daily per account | 200 chat turns, 50 voice notes, 5,000 spoken characters. Tokens unlimited. | 429 `usage_limit_reached` with `Retry-After` until 00:00 UTC |
| Daily for all accounts | 2,000 chat turns, 500 voice notes, 50,000 spoken characters. Tokens unlimited. | Same, with a capacity message |

Budgets are reserved before each provider call and refunded when the call fails. Chat tokens use the totals Groq reports after each turn. A spent speech budget returns the text reply without audio. Messages that match the local crisis patterns receive the fixed crisis reply even when the chat budget is spent, because that path makes no provider call. A voice note is counted when it is transcribed. Rate-limit windows are per process and reset on restart. Budgets are stored in the database and shared by all workers. [Usage service](../backend/app/services/usage.py)

## Profile, chat, and memory contracts

- **Profile.** `preferred_name` is trimmed and must be 1–50 characters. `age` is a strict integer from 1 to 130 on writes. `gender` is optional and accepts `woman`, `man`, `nonbinary`, or `another`. `preferred_language` accepts `english`, `hindi`, or `hinglish` and defaults to English. `hindi_address` accepts `neutral`, `feminine`, or `masculine` and defaults to neutral. Legacy stored profiles can return a null age. [Profile routes](../backend/app/api/profile.py)
- **Text turns.** Send `persona` and `message` (non-blank, up to `MAX_MESSAGE_CHARS`). Optional fields are `conversation_id` (empty default), `remember` (true), `voice_replies` (true), `save_details` (false), `turn_id` (a client-generated ID, empty default), and `history` (earlier turns of a temporary chat; ignored when `remember` is true). Both turn routes resolve legacy persona aliases and return 404 for an unknown character or 403 for an ineligible Partner. The browser's partner preference is local and the server authorizes both options for an eligible adult.
- **Voice turns.** Supply `audio`, `persona`, the same optional thread/consent fields including `turn_id`, `history` as a JSON string, and optional `voice_mode` (`auto`, `companion`, `default`, or `text`). Unavailable voice choices fall back to text. Empty audio or transcription returns 400. A transcript over `MAX_MESSAGE_CHARS` returns 400 `message_too_long`. Audio capture requires browser microphone permissions and a secure context such as localhost or HTTPS.
- **Turn response.** `{reply, crisis, audio_b64, transcript, ai_notice, replayed}`. `replayed` is true when a retried `turn_id` was answered from the saved conversation. Audio is optional base64-encoded MP3. The input transcript is present for a completed voice turn. Explicit voice requests can override occasional audio preferences where supported. Crisis replies and the text-only mode suppress synthesis. Expected synthesis provider failures degrade to text. Groq provider failures map to 502, 503, or (timeouts) 504 without exposing provider responses. [Chat routes](../backend/app/api/chat.py)
- **Turn coordination.** A thread (`account:history-key[:conversation-id]`) runs one turn at a time. A second request for the same thread gets 409 `turn_in_progress`; the frontend retries it after `Retry-After`. With `remember=true`, the user message is stored under its `turn_id`. Repeating a `turn_id` that already has a reply returns that reply with `replayed: true`, `audio_b64: null`, and no model call, transcription, budget use, or usage event. A retried voice note gets its stored transcript without being transcribed again. Repeating a `turn_id` whose earlier attempt failed replaces the unanswered message. Temporary chats keep nothing on the server, so a retry there generates a new reply. The guard is per process. [Turn service](../backend/app/services/turns.py)
- **Temporary-chat history.** With `remember=false`, the browser sends up to 12 recent delivered turns as `history`. The server passes them to the model as untrusted context from the device and stores nothing. The reviewer also uses them to avoid repeating a reply or wrongly flagging a reference to an earlier turn as invented memory.
- **Saved details.** Listing, deletion, and sharing always scope to the verified account and the saving companion's history key. Shared details can be retrieved in future consented turns with other companions. Accounts without an adult profile never retrieve shared details from Partner scopes. Saved details have no manual create or edit endpoint. [Memory routes](../backend/app/api/memories.py)

## Game contracts

- **Match body.** `{id, game, companion, companion_style, difficulty, status: active|paused|completed|abandoned, version, participants:[{seat, kind: human|companion, companion, marker}], position:{board:[9 × "X"|"O"|null]}, turn: human|companion|null, legal_moves, outcome: win|loss|draw|null, winner, winning_cells, moves:[{seq, actor, action, created_at}], reaction:{event, text, language, version}|null, chat:{enabled, remaining}, previous_match_id, created_at, updated_at, completed_at, replayed}`. `outcome` is from the user's side. `legal_moves` is empty unless the user can move.
- **Authority.** The server ignores any board, winner or score a client might send; request models accept only the fields above and reject extras. Moves are validated by the engine, and the companion's move comes from the engine at the chosen level. Difficulty never changes during a match.
- **Conflicts (409).** `version_conflict` (stale `version` or a concurrent write), `cell_taken`, `not_your_turn`, `not_companion_turn`, `match_paused` and `match_finished`. Each 409 body adds `match`, the latest match, so the client can redraw without another request.
- **Other codes.** 422 `invalid_difficulty` (and the usual `validation_error`), 404 `not_found` for unknown games and other accounts' matches, 403 `forbidden` for an ineligible companion (the Partner 18+ rule), 403 `game_chat_disabled`, 429 `game_chat_limit` when the match's chat allowance is spent, plus the chat route's usual `rate_limited`, `usage_limit_reached`, `turn_in_progress` and provider errors.
- **Costs.** Creating, moving, the computer opponent and reactions make no model call and use no budget. Table chat counts as one chat turn against the daily budget and `GAMES_CHAT_PER_MATCH` (default 20). Its replies are text only, and nothing from it is stored.
- **Limits.** Game writes share the per-account write limit (120/minute). Table chat also uses the chat rate limit (30/minute).

## Provider boundaries

| Provider | Current use | Relevant configuration names |
| --- | --- | --- |
| Supabase Auth | Server-to-server `/auth/v1/otp` and `/auth/v1/verify` via HTTPX. Verifies the returned UUID and email before issuing a Saathi session. No retries, to avoid duplicate emails. | `SUPABASE_URL` (HTTPS), `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_TIMEOUT_SECONDS` (8), email templates and SMTP in Supabase |
| Groq | ChatGroq structured turns and AsyncGroq transcription of submitted audio notes. Default models are `openai/gpt-oss-120b` and `whisper-large-v3`. | `GROQ_API_KEY`, `CHAT_MODEL`, `STT_MODEL`, `GROQ_TIMEOUT_SECONDS` / `STT_TIMEOUT_SECONDS` (30) |
| ElevenLabs | Optional MP3 synthesis using the configured stock voices and the default `eleven_multilingual_v2` model. | `ELEVENLABS_API_KEY`, `DEFAULT_VOICE_ID`, `CHARACTER_VOICE_IDS`, `TTS_MODEL`, `TTS_TIMEOUT_SECONDS` (30) |
| SQLite or PostgreSQL | Async SQLAlchemy application data and LangGraph saver state. PostgreSQL may use a private database hosted by the same provider as Auth. | `DATABASE_URL`, `CHECKPOINT_PATH` |

Groq and ElevenLabs calls retry at most `PROVIDER_MAX_RETRIES` (1) times, replacing the SDK defaults of two retries with 60- and 240-second timeouts. The SDKs retry only timeouts, connection errors, 408, 409, 429, and 5xx responses. With one local-review retry, a single turn can wait about two minutes in the worst case. The active response review is local. The client stops waiting after 150 seconds and offers a retry. `JUDGE_MODEL` is retained for experiments. The dependency manifests include a Google GenAI adapter and the active chat routes use Groq. See the [backend configuration](../backend/README.md), [backend example](../backend/.env.example), and [frontend example](../frontend/.env.example) for supported settings. Keep API keys and database credentials server-side.
