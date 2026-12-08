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
| `GET /memories?persona=<key>` | Session | Lists unexpired details saved by that companion for the current account. Each has `id`, `kind`, `quote`, `shared`, and `created_at`. |
| `DELETE /memories` | Session, allowed Origin | JSON `{persona}`. Deletes all details saved by that companion for the account. Returns `{ok:true}`. |
| `DELETE /memories/{id}` | Session, allowed Origin | JSON `{persona}`. Deletes the scoped item or returns 404. Returns `{ok:true}` on success. |
| `PUT /memories/{id}/sharing` | Session, allowed Origin | JSON `{persona,shared}`. Updates sharing on the scoped unexpired detail and returns `{shared}` or 404. |

Session identity comes from the cookie. The optional `X-Saathi-Account` header detects a different account in another tab. A mismatch returns 401. Protected writes and OTP routes require an Origin in `CORS_ORIGINS`. Auth, profile, chat, and memory responses use `Cache-Control: no-store`. The default cookie is Secure, HttpOnly, SameSite=Lax, Path=/, and named `__Host-saathi_session`. With the local-development setting `AUTH_COOKIE_SECURE=false`, the cookie is named `saathi_session`. Session lifetime defaults to 30 days and can be configured between 1 and 90. [Auth implementation](../backend/app/api/auth.py)

## Profile, chat, and memory contracts

- **Profile.** `preferred_name` is trimmed and must be 1–50 characters. `age` is a strict integer from 1 to 130 on writes. `gender` is optional and accepts `woman`, `man`, `nonbinary`, or `another`. `preferred_language` accepts `english`, `hindi`, or `hinglish` and defaults to English. `hindi_address` accepts `neutral`, `feminine`, or `masculine` and defaults to neutral. Legacy stored profiles can return a null age. [Profile routes](../backend/app/api/profile.py)
- **Text turns.** Send `persona` and `message`. Optional fields are `conversation_id` (empty default), `remember` (true), `voice_replies` (true), and `save_details` (false). Both turn routes resolve legacy persona aliases and return 404 for an unknown character or 403 for an ineligible Partner. The browser's partner preference is local and the server authorizes both options for an eligible adult.
- **Voice turns.** Supply `audio`, `persona`, the same optional thread/consent fields, and optional `voice_mode` (`auto`, `companion`, `default`, or `text`). Unavailable voice choices fall back to text. Empty transcription returns 400. Audio capture requires browser microphone permissions and a secure context such as localhost or HTTPS.
- **Turn response.** `{reply, crisis, audio_b64, transcript, ai_notice}`. Audio is optional base64-encoded MP3. The input transcript is present for a completed voice turn. Explicit voice requests can override occasional audio preferences where supported. Crisis replies and the text-only mode suppress synthesis. Expected synthesis provider failures degrade to text. Groq provider failures are mapped to 502 or 503 rather than exposing provider responses. [Chat routes](../backend/app/api/chat.py)
- **Saved details.** Listing, deletion, and sharing always scope to the verified account and the saving companion's history key. Shared details can be retrieved in future consented turns with other companions. Saved details have no manual create or edit endpoint. [Memory routes](../backend/app/api/memories.py)

## Provider boundaries

| Provider | Current use | Relevant configuration names |
| --- | --- | --- |
| Supabase Auth | Server-to-server `/auth/v1/otp` and `/auth/v1/verify` via HTTPX. Verifies the returned UUID and email before issuing a Saathi session. | `SUPABASE_URL` (HTTPS), `SUPABASE_PUBLISHABLE_KEY`, email templates and SMTP in Supabase |
| Groq | ChatGroq structured turns and AsyncGroq transcription of submitted audio notes. Default models are `openai/gpt-oss-120b` and `whisper-large-v3`. | `GROQ_API_KEY`, `CHAT_MODEL`, `STT_MODEL` |
| ElevenLabs | Optional MP3 synthesis using the configured stock voices and the default `eleven_multilingual_v2` model. | `ELEVENLABS_API_KEY`, `DEFAULT_VOICE_ID`, `CHARACTER_VOICE_IDS`, `TTS_MODEL` |
| SQLite or PostgreSQL | Async SQLAlchemy application data and LangGraph saver state. PostgreSQL may use a private database hosted by the same provider as Auth. | `DATABASE_URL`, `CHECKPOINT_PATH` |

The active response review is local. `JUDGE_MODEL` is retained for experiments. The dependency manifests include a Google GenAI adapter and the active chat routes use Groq. See the [backend configuration](../backend/README.md), [backend example](../backend/.env.example), and [frontend example](../frontend/.env.example) for supported settings. Keep API keys and database credentials server-side.
