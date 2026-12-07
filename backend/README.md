# Saathi backend

Run commands from this directory so `.env` and relative database paths resolve
consistently. See the [root README](../README.md) for frontend setup.

## Installation and startup

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp -n .env.example .env
```

Fill in the API keys and stock voice ID in `.env`. Set up
[email sign-in](../README.md#email-sign-in) before testing chat and memories.
Then run:

```sh
python -m uvicorn app.main:app --reload
```

The API exposes `GET /health`, `GET /personas`, `POST /chat`, and
`POST /chat/voice`. Interactive documentation is at `http://localhost:8000/docs`.
API clients use the session cookie issued by `POST /auth/verify-code` and
send `persona` and `is_adult` on each turn. Browser write requests include an
`Origin` from `CORS_ORIGINS`. Text requests
also send `message`, while voice requests upload an `audio` file as multipart
form data. `user_name` and `persona_name` are optional.
Both routes also accept optional `conversation_id`, `remember` (default true),
and `voice_replies` (default true). A conversation ID isolates each saved chat.
Disabling memory uses an uncheckpointed graph for each turn. Disabling
occasional voice replies still allows an explicit request for a voice note.

`/chat` returns 403 for a non-adult requesting partner and 404 for an unknown
persona. The response includes `reply`, `crisis`, `audio_b64`, `transcript`, and
`ai_notice`; audio is an MP3 encoded as Base64 when voice is selected.
If speech synthesis fails or returns no audio, the endpoint still returns the
generated text, records usage, and leaves `audio_b64` null. The server logs a
sanitized error type and status for diagnosis.
For friend, sibling, parent, and partner, an explicit request such as "send me a
voice note" or "voice note bhejo" selects audio for that turn without the usual
random selection or comforting-strategy requirement. Counsellor and crisis
responses remain text only. The preference is reset on the next message.

Use a stock voice that your ElevenLabs plan permits through the API. Community
Voice Library voices require a paid plan for API use, even if you can preview
them on the website. A `402` response indicates a plan restriction; changing
API keys does not remove it. Check your account's available built-in voices.

## Configuration

| Environment variable | Purpose / default |
| --- | --- |
| `GROQ_API_KEY` | Chat, judge, and speech transcription credentials |
| `ELEVENLABS_API_KEY` | Speech synthesis credentials |
| `DEFAULT_VOICE_ID` | Stock voice used when a persona has no voice override |
| `DATABASE_URL` | `sqlite+aiosqlite:///./saathi.db` |
| `CHECKPOINT_PATH` | `./checkpoints.db`, used in SQLite mode |
| `CORS_ORIGINS` | JSON array, default `["http://localhost:5173"]` |
| `CHAT_MODEL`, `JUDGE_MODEL`, `STT_MODEL`, `TTS_MODEL` | Provider model overrides |
| `LATE_HOUR`, `SESSION_LIMIT` | Partner prompt reminder thresholds |
| `MAX_CHECKER_RETRIES` | Bounded local-review retries, default 1 |
| `AI_NOTICE_EVERY_HOURS` | Reminder interval, default 3 |

Conversation checkpoints are scoped by the verified account, persona, and optional
conversation ID and persist across restarts. FastAPI hashes session tokens before
storing them in the database. `GET /auth/me` restores the current account and
`POST /auth/logout` revokes the current session.
When conversation memory is enabled, the redesigned frontend also saves visible
messages on this device, so saved chats can be reopened from Conversations.
Manage Memory clears those local chats and starts new conversation threads; it
does not erase historical server records. Turning memory off stops local history
storage and uses an uncheckpointed graph, so those turns do not write transcripts
or emotional assessments. Usage metadata is still recorded.
AI notice timestamps are in process memory and reset on server restart.
The adult checkbox is self-reported; this prototype does not implement signup
or verified age checks.

## PostgreSQL option

Create a PostgreSQL database and user with permission to create tables, then set:

```dotenv
DATABASE_URL=postgresql+psycopg://saathi:saathi@localhost:5432/saathi
```

Use your own credentials and host. Startup creates the application tables and
initializes LangGraph's PostgreSQL checkpoint tables in that database.
`CHECKPOINT_PATH` is unused in this mode. Switching storage backends does not
copy existing SQLite data or checkpoints into PostgreSQL.

On startup, an existing `usuage_events` table is renamed to `usage_events` if
the correctly named table does not already exist. This retains its rows. If both
tables already exist, neither is removed or merged; inspect and reconcile them
before relying on combined usage reports.

## Tests and live checks

```sh
python -m pytest
```

Tests isolate storage in temporary SQLite files and mock provider calls. They
exercise the real startup, graph, HTTP routes, and checkpoint reopening without
requiring credentials. PostgreSQL connectivity and real provider output require
a separate live check with your configured services.

Try `/health`, `/personas`, a normal `/chat`, partner with `is_adult=false`, and
an unknown persona. Test a recorded Hindi voice message through the frontend,
check its transcript, and play a spoken response. Keep the same user ID and
persona after restarting the server to check conversation memory.

## Emotional context and saved details

The normal route now combines tentative emotion/intensity/confidence, intent,
language, strategy, safety assessment and the natural reply in one Groq request.
Only the conversational reply is exposed. Deterministic keyword safety handles
obvious crises without a model call; indirect risks are checked in the combined
assessment. Local review catches explicit boundary violations, repetition, stock
phrases, unwanted lists and advice during venting, with a bounded retry.

Persona profiles and diverse examples live in `app/personas/prompts/`. The
architecture review and limitations are in [conversation-design.md](docs/conversation-design.md).
The independent judge model is retained for experiments but is not on the normal
route. The provider can still fail, and pattern checks do not guarantee semantic
safety. A local, persona-aware fallback prevents malformed metadata leaking.

`save_details` is a separate opt-in, default false, for both JSON and voice forms.
It requires `remember=true`. Enable **Save a few details across chats** under
Preferences to save non-sensitive preferences, goals or events across chats with
that companion. A maximum of two short exact user quotes can be proposed per
turn. Quotes are filtered, deduplicated, capped and expire after 90 days by
default. Sensitive details and emotion profiles are excluded. The main chat
history/checkpoints are separate from these records.

Manage Memory lists and deletes one or all saved details for a companion.
Disabling consent prevents use and saving without deleting existing details.
The API scopes all saved-detail operations to the signed-in account.

- `GET /memories?persona=...` lists unexpired details.
- `DELETE /memories/{id}` removes one detail, with JSON `{ "persona": "friend" }`.
- `DELETE /memories` removes all for that persona, with the same JSON body.

Additional optional environment controls:

| Variable | Default |
| --- | --- |
| `HISTORY_MESSAGE_LIMIT` | 12 |
| `HISTORY_CHAR_BUDGET` | 12000 |
| `MAX_TURN_OUTPUT_TOKENS` | 1600 |
| `CONVERSATION_TIMEZONE` | Asia/Kolkata |
| `MEMORY_MAX_ITEMS` / `MEMORY_CONTEXT_ITEMS` | 20 / 4 |
| `MEMORY_TTL_DAYS` | 90 |

Voice delivery adjusts bounded speed and stability by persona and tentative text
context. Low-confidence estimates keep a neutral delivery. Multilingual v2 uses
supported speed/stability controls; other configured models get only conservative
shared controls. Punctuation supplies pauses, emojis are removed from spoken
text, and the transcript is not treated as reliable evidence of vocal emotion.
No new API providers, subscriptions or infrastructure are required.

For a small synthetic live evaluation using your existing Groq quota:

```sh
python -m eval.run --live --limit 10 --output /tmp/saathi-eval.json
```

Offline tests use no paid services. Live results report same-input persona
variation, tentative context, request count, tokens and latency. Human review is
still required for naturalness, cultural fit and emotional appropriateness.
