# Saathi architecture

This describes the checked-in implementation at source baseline `01d282f` on 8 December 2026, with the backend foundation added on 9 December 2026. See [project status](PROJECT_STATUS.md) for verification and rollout gaps.

## Repository map

| Path | Responsibility |
| --- | --- |
| [frontend/](../frontend/) | Active React 19 and Vite 8 application. JavaScript/JSX, plain CSS, and shared UI primitives. |
| [frontend/src/App.jsx](../frontend/src/App.jsx) | Session restoration, onboarding, active workspace state, account preferences, chat histories, and request coordination. |
| [frontend/src/components/](../frontend/src/components/) and [frontend/src/lib/](../frontend/src/lib/) | Workspace layout, screen components, state normalization, routing, audio capture, and feature-specific helpers. |
| [frontend/public/images/](../frontend/public/images/) | Realistic companion portraits and illustrations for Home, games, and relaxation. |
| [backend/app/](../backend/app/) | Python 3.13+ FastAPI service. Routers, Pydantic contracts, async SQLAlchemy storage, LangGraph, persona registry, and voice adapters. |
| [backend/app/core/](../backend/app/core/) | Cross-cutting: error envelope, structured logging, rate limiter, ASGI middleware, and keyset pagination. |
| [app/api/deps.py](../backend/app/api/deps.py), [app/schemas/](../backend/app/schemas/), [app/services/](../backend/app/services/), [app/repositories/](../backend/app/repositories/) | Layers for new features: shared route dependencies, response models, logic, and queries. Daily usage budgets are the first service. |
| [backend/app/db/migrations/](../backend/app/db/migrations/) | Alembic environment and revisions for application tables. `python -m app.db.migrate` applies them. |
| [backend/tests/](../backend/tests/), [frontend/tests/](../frontend/tests/) | Pytest and Node test runner suites. The frontend uses React Testing Library and jsdom. |
| [backend/eval/](../backend/eval/) | Separate model-quality evaluation runner. Provider-backed evaluation is outside the regular tests. |
| [persona_image/](../persona_image/) | Original category portrait assets. The frontend loads its served portraits from `frontend/public/images/personas/`. |
| [saathi/](../saathi/) | Unused Vite starter. The active workspace is served from `frontend/`. |

The frontend dependency contract lives in [package.json](../frontend/package.json) and [package-lock.json](../frontend/package-lock.json). The installed Vite version accepts Node 20.19+ in the 20.x line or Node 22.12+. Python manifests are [pyproject.toml](../backend/pyproject.toml), [uv.lock](../backend/uv.lock), [requirements.txt](../backend/requirements.txt), and [requirements-dev.txt](../backend/requirements-dev.txt). Alembic is the only dependency added for the foundation. The dev requirements add pytest. Uvicorn runs `app.main:app`. The `backend` console script in the Python package is a packaging stub. Supabase handles email OTP, Groq handles model inference and transcription, and ElevenLabs synthesizes optional audio.

## Request and navigation flow

1. The browser starts at the public landing page when signed out. [The API client](../frontend/src/api/client.js) requests and verifies an email code or restores a session via `/auth/me`. Backend-issued HTTP-only cookies supply identity.
2. After authentication, the browser loads the saved profile. A missing age leads to profile onboarding. Verified sign-in and onboarding lead to Chats. Signed-in deep links to other screens are also supported.
3. [The workspace shell](../frontend/src/components/AppLayout.jsx) contains collapsible desktop navigation and mobile Home, Chats, Voice, Diary, and More navigation. [The route helper](../frontend/src/lib/routes.js) uses the browser History API. A production host should serve the frontend entry point for workspace paths and route API requests separately.
4. Chats and Voice Lounge share the same send handler in `App.jsx`. [State helpers](../frontend/src/lib/state.js) normalize old threads and companion aliases and derive eligible companions, activity order, and the adult partner preference.
5. FastAPI validates the authenticated account and partner eligibility, resolves the character and thread, reserves the daily budget, invokes the appropriate graph, records usage, and returns text plus optional audio. Browser state applies the reply to the originating thread even after the user switches screens.

## Backend request handling

Middleware runs from the outside in: request context, `no-store` headers, CORS, error boundary, body-size limit, and then FastAPI's handlers and routes. [Middleware](../backend/app/core/middleware.py)

- **Request context.** Each request gets an `X-Request-ID` and one access-log line with the method, route template, status, and duration. A signed-in request also logs a 12-character SHA-256 account reference. Logs never include query strings, bodies, cookies, message text, transcripts, or saved details. Libraries that log SQL parameters or request lines below WARNING are pinned to WARNING. Formatters redact emails, key-like strings, and tokens, and log exceptions as type and stack frames without the message. [Logging](../backend/app/core/logging.py)
- **Errors.** Expected errors raise `AppError` subclasses or `HTTPException`. Handlers return the shared `{detail, code, request_id}` envelope. The error boundary sits inside CORS, so browsers can read unexpected 500s.
- **Request limits.** The body-size limit checks the declared and streamed length. Sliding-window rate limits are route dependencies keyed by client address before sign-in, or by account after it. They live in each process's memory, so use one worker or accept per-worker limits. Behind a proxy, run Uvicorn with `--proxy-headers --forwarded-allow-ips=<proxy>`. [Limits](../backend/app/core/limits.py)
- **Provider budgets.** The usage service upserts per-account and all-accounts counters in `provider_usage_daily` before each Groq chat turn, transcription, or ElevenLabs synthesis, and refunds them on failure. Tokens are recorded from Groq's reported totals. Fixed crisis replies skip the chat budget. [Usage](../backend/app/services/usage.py)
- **Provider calls.** Each Groq and ElevenLabs call has a configurable timeout and at most `PROVIDER_MAX_RETRIES` retries. Supabase OTP calls have a timeout and are not retried.

## Companion response pipeline

- [Graph builder](../backend/app/graph/builder.py) and [response node](../backend/app/graph/nodes/respond.py) check for crisis risk before drafting. A normal turn combines text-based understanding and a persona reply in one structured request. Local review can trigger bounded regeneration or a localized fallback. The fixed crisis replies bypass audio.
- [Runtime context](../backend/app/graph/context.py) passes the preferred name, age band, language, explicit Hindi form of address, and relevant consented quotes to prompt composition. Account email, exact age, and profile gender are excluded from that model context.
- Default prompt input limits are 12 recent messages and 12,000 history characters. Normal finalization also bounds the message list in current graph state. Previously stored checkpoints are a separate retention concern. See [database](DATABASE.md).
- `remember=false` uses an uncheckpointed graph. Saved-detail retrieval and capture also require `save_details=true`. The frontend defaults that second consent to off.
- The response node adds Groq's reported `total_tokens` to the per-turn `provider_tokens` state field, including review retries, for the token budget.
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

Chats shows one adult partner. The browser picks the explicit saved preference first, followed by the most recent partner with messages, a gender-based suggestion when available, and the registry default. FastAPI independently applies the saved age threshold of 18 to both Partner chat endpoints. Memory management can show both Partner scopes for an adult account. Kabir defaults to text and can use synthesis with a configured character voice.
