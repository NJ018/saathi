# Saathi architecture

This describes the checked-in implementation at source baseline `01d282f` on 8 December 2026, with the backend foundation added on 9 December 2026 and conversation hardening on 10 December 2026. See [project status](PROJECT_STATUS.md) for verification and rollout gaps.

## Repository map

| Path | Responsibility |
| --- | --- |
| [frontend/](../frontend/) | Active React 19 and Vite 8 application. JavaScript/JSX, plain CSS, and shared UI primitives. |
| [frontend/src/App.jsx](../frontend/src/App.jsx) | Session restoration, onboarding, active workspace state, account preferences, chat histories, and request coordination. |
| [frontend/src/components/](../frontend/src/components/) and [frontend/src/lib/](../frontend/src/lib/) | Workspace layout, screen components, state normalization, routing, audio capture, and feature-specific helpers. [turns.js](../frontend/src/lib/turns.js) holds the retry, failure, interrupted-turn, and temporary-history rules. |
| [frontend/public/images/](../frontend/public/images/) | Realistic companion portraits and illustrations for Home, games, and relaxation. |
| [backend/app/](../backend/app/) | Python 3.13+ FastAPI service. Routers, Pydantic contracts, async SQLAlchemy storage, LangGraph, persona registry, and voice adapters. |
| [backend/app/core/](../backend/app/core/) | Cross-cutting: error envelope, structured logging, rate limiter, ASGI middleware, and keyset pagination. |
| [app/api/deps.py](../backend/app/api/deps.py), [app/schemas/](../backend/app/schemas/), [app/services/](../backend/app/services/), [app/repositories/](../backend/app/repositories/) | Layers for new features: shared route dependencies, response models, logic, and queries. Services: daily usage budgets, turn coordination (`turns`), companion eligibility, and in-process metrics. |
| [backend/app/db/migrations/](../backend/app/db/migrations/) | Alembic environment and revisions for application tables. `python -m app.db.migrate` applies them. |
| [backend/tests/](../backend/tests/), [frontend/tests/](../frontend/tests/) | Pytest and Node test runner suites. The frontend uses React Testing Library and jsdom. |
| [backend/eval/](../backend/eval/) | 112 synthetic multi-turn scenarios across the nine characters (run offline by pytest) and an opt-in live runner. Provider-backed evaluation is outside the regular tests. |
| [persona_image/](../persona_image/) | Original category portrait assets. The frontend loads its served portraits from `frontend/public/images/personas/`. |
| [saathi/](../saathi/) | Unused Vite starter. The active workspace is served from `frontend/`. |

The frontend dependency contract lives in [package.json](../frontend/package.json) and [package-lock.json](../frontend/package-lock.json). The installed Vite version accepts Node 20.19+ in the 20.x line or Node 22.12+. Python manifests are [pyproject.toml](../backend/pyproject.toml), [uv.lock](../backend/uv.lock), [requirements.txt](../backend/requirements.txt), and [requirements-dev.txt](../backend/requirements-dev.txt). Alembic is the only dependency added for the foundation. The dev requirements add pytest. Uvicorn runs `app.main:app`. The `backend` console script in the Python package is a packaging stub. Supabase handles email OTP, Groq handles model inference and transcription, and ElevenLabs synthesizes optional audio.

## Request and navigation flow

1. The browser starts at the public landing page when signed out. [The API client](../frontend/src/api/client.js) requests and verifies an email code or restores a session via `/auth/me`. Backend-issued HTTP-only cookies supply identity.
2. After authentication, the browser loads the saved profile. A missing age leads to profile onboarding. Verified sign-in and onboarding lead to Chats. Signed-in deep links to other screens are also supported.
3. [The workspace shell](../frontend/src/components/AppLayout.jsx) contains collapsible desktop navigation and mobile Home, Chats, Voice, Diary, and More navigation. [The route helper](../frontend/src/lib/routes.js) uses the browser History API. A production host should serve the frontend entry point for workspace paths and route API requests separately.
4. Chats and Voice Lounge share the same send handler in `App.jsx`. [State helpers](../frontend/src/lib/state.js) normalize old threads and companion aliases and derive eligible companions, activity order, and the adult partner preference.
5. FastAPI validates the authenticated account and partner eligibility, resolves the character and thread, takes the thread's turn guard, answers a repeated `turn_id` from the checkpoint, otherwise reserves the daily budget, invokes the appropriate graph, records usage and metrics, and returns text plus optional audio. Browser state applies the reply to the originating thread even after the user switches screens or companions.

## Turn reliability

- **Identity.** Each user message gets a `turnId` (a UUID) that is sent as `turn_id` and kept on the message in browser history. Retries reuse it, including a Voice Lounge resend of the same recording.
- **Client states.** A message is `sending` until its reply arrives, then plain. A failure marks it `failed` with a friendly `failure.text` and `retryable` flag, shown under the bubble with **Retry** and **Remove**. Retrying keeps the same message (no duplicate). A reply the server had already produced (`replayed`) is placed beside the original message. A fresh reply to an older retried message moves that message to the end.
- **Automatic recovery.** 409 `turn_in_progress` is retried after `Retry-After`, up to 10 times. A network failure is retried once after 1.5 seconds. When `navigator.onLine` is false the turn waits for the `online` event. Each attempt stops after 150 seconds. Other failures wait for the user.
- **Cancellation.** **Stop waiting** under the typing indicator aborts the request and frees the conversation. Signing out or switching accounts aborts pending turns. Messages still marked `sending` when the page reloads load as interrupted, with a retry for text turns. A voice note is retryable only while its recording is in memory.
- **Server.** [Turn service](../backend/app/services/turns.py): a per-process guard admits one turn per thread, and stored message IDs `turn-<turn_id>` make retries idempotent for saved conversations. The guard covers the voice route before transcription.

## Backend request handling

Middleware runs from the outside in: request context, `no-store` headers, CORS, error boundary, body-size limit, and then FastAPI's handlers and routes. [Middleware](../backend/app/core/middleware.py)

- **Request context.** Each request gets an `X-Request-ID` and one access-log line with the method, route template, status, and duration. A signed-in request also logs a 12-character SHA-256 account reference. Logs never include query strings, bodies, cookies, message text, transcripts, or saved details. Libraries that log SQL parameters or request lines below WARNING are pinned to WARNING. Formatters redact emails, key-like strings, and tokens, and log exceptions as type and stack frames without the message. [Logging](../backend/app/core/logging.py)
- **Errors.** Expected errors raise `AppError` subclasses or `HTTPException`. Handlers return the shared `{detail, code, request_id}` envelope. The error boundary sits inside CORS, so browsers can read unexpected 500s.
- **Request limits.** The body-size limit checks the declared and streamed length. Sliding-window rate limits are route dependencies keyed by client address before sign-in, or by account after it. They live in each process's memory, so use one worker or accept per-worker limits. Behind a proxy, run Uvicorn with `--proxy-headers --forwarded-allow-ips=<proxy>`. [Limits](../backend/app/core/limits.py)
- **Provider budgets.** The usage service upserts per-account and all-accounts counters in `provider_usage_daily` before each Groq chat turn, transcription, or ElevenLabs synthesis, and refunds them on failure. Tokens are recorded from Groq's reported totals. Fixed crisis replies skip the chat budget. [Usage](../backend/app/services/usage.py)
- **Provider calls.** Each Groq and ElevenLabs call has a configurable timeout and at most `PROVIDER_MAX_RETRIES` retries. Supabase OTP calls have a timeout and are not retried.
- **Metrics.** Every turn records latency, outcome (`answered`, `fallback`, `crisis`, `replayed`, `conflict`, or `failed:<code>`), model calls, checker retries, repaired outputs, input and output tokens, voice notes, and spoken characters in process memory, and logs a matching `chat_turn` event with no content. Estimated cost uses the `COST_*` prices and is null until they are set. `GET /internal/metrics` exposes the totals to a bearer `METRICS_TOKEN`. Counters are per worker and reset on restart; the log events are the durable record. [Metrics](../backend/app/services/metrics.py)

## Companion response pipeline

- [Graph builder](../backend/app/graph/builder.py) and [response node](../backend/app/graph/nodes/respond.py) check for crisis risk before drafting. A normal turn combines text-based understanding and a persona reply in one structured request. Local review can trigger bounded regeneration or a localized fallback. The fixed crisis replies bypass audio.
- **Parsing.** The reply, crisis flag, and assessment come from one JSON object. Strict validation runs first. If only metadata is malformed (an unknown emotion, an out-of-range number, an extra key), a non-empty reply with a real boolean crisis flag is kept, the invalid fields fall back to defaults, and the turn is counted as repaired. Anything less trustworthy is a failed generation that gets the bounded retry.
- **Multi-turn context.** The prompt includes a persona anchor ("Stay {name} ({role})"), the openings and questions of the last three replies so they are not repeated, and a tentative context trail. The trail holds the emotion, intensity, intent, strategy, and a topic of up to 60 characters from the last three turns, persisted in the checkpoint and framed as estimates. A brief message such as "ok", "hmm" or an emoji is read as a continuation and keeps the recent conversation's language.
- **Language.** An explicit request ("in Hindi", "Hinglish mein") wins, then the message's own script or Roman-Hindi words, then, for brief messages, the most recent substantive earlier message, then the profile preference.
- **Local review.** The checker rejects boundary violations, "as an AI language model", and "I understand exactly how you feel" anywhere. "Your feelings are valid" and "I'm sorry to hear that" are rejected only when little else is said. Venting checks catch "you should", "why don't you", "have you tried" and similar phrasings, but not "you shouldn't have to" or "you should be proud". The follow-up-question rule applies only when the draft and the two previous replies all end on a question.
- **No streaming.** Replies are returned complete. The crisis flag and the checker verdict apply to the whole reply, so streaming would show unchecked drafts. [Decision](DECISIONS.md)
- [Runtime context](../backend/app/graph/context.py) passes the preferred name, age band, language, explicit Hindi form of address, and relevant consented quotes to prompt composition. Account email, exact age, and profile gender are excluded from that model context.
- Default prompt input limits are 12 recent messages and 12,000 history characters. Normal finalization also bounds the message list in current graph state. Previously stored checkpoints are a separate retention concern. See [database](DATABASE.md).
- `remember=false` uses an uncheckpointed graph. The browser supplies recent turns as `history`, which reach the prompt as untrusted device context. Saved-detail retrieval and capture also require `save_details=true`. The frontend defaults that second consent to off.
- The response node adds Groq's reported tokens to per-turn state (`provider_tokens`, `input_tokens`, `output_tokens`, `provider_calls`), including review retries, for the token budget and metrics.
- Groq transcribes submitted voice notes. Optional ElevenLabs speech uses character voice settings and delivery profiles. Voice Lounge states describe recording, processing, or playing a note. The current transport sends discrete requests.

Source references for this flow are [chat routes](../backend/app/api/chat.py), [model setup](../backend/app/llm.py), [voice helpers](../backend/app/voice/), and the earlier [conversation design review](../backend/docs/conversation-design.md).

## Persona and history identity

[The registry](../backend/app/personas/registry.py) separates visible character IDs from persisted history keys. Preserve both when changing labels, prompts, or portraits. Prompts live under [personas/prompts](../backend/app/personas/prompts/) and cover English, Hindi, and Hinglish.

| Character | Relationship | Character ID | History key |
| --- | --- | --- | --- |
| Aarav | Male Friend | `aarav` | `friend` |
| Meera | Female Friend | `meera` | `meera` |
| Arjun Bhaiya | Elder Brother | `arjun` | `arjun` |
| Ananya Didi | Elder Sister | `ananya` | `sibling` |
| Papa | Father | `papa` | `papa` |
| Maa | Mother | `maa` | `parent` |
| Kabir | Counsellor | `kabir` | `counsellor` |
| Aditya | Male Partner | `aditya` | `aditya` |
| Kiara | Female Partner | `kiara` | `partner` |

Chats shows one adult partner. The browser picks the explicit saved preference first, followed by the most recent partner with messages, a gender-based suggestion when available, and the registry default. FastAPI independently applies the saved age threshold of 18 to both Partner chat endpoints and to listing and sharing Partner saved details ([eligibility](../backend/app/services/eligibility.py)). Shared Partner details never reach other companions for accounts without an adult profile. Memory management can show both Partner scopes for an adult account. Deletion is always allowed. Kabir defaults to text and can use synthesis with a configured character voice.
