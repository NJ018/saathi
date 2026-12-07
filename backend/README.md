# Saathi backend

Run commands from this directory so `.env` and relative database paths resolve
consistently. See the [root README](../README.md) for frontend setup.

## Installation and startup

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
```

Fill in the API keys and stock voice ID in `.env`, then run:

```sh
python -m uvicorn app.main:app --reload
```

The API exposes `GET /health`, `GET /personas`, `POST /chat`, and
`POST /chat/voice`. Interactive documentation is at `http://localhost:8000/docs`.
API clients send `user_id`, `persona`, and `is_adult` on each turn; text requests
also send `message`, while voice requests upload an `audio` file as multipart
form data. `user_name` and `persona_name` are optional.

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
| `MAX_CHECKER_RETRIES` | Number of retries after the initial draft, default 2 |
| `AI_NOTICE_EVERY_HOURS` | Reminder interval, default 3 |

Conversation checkpoints are scoped by `user_id:persona` and persist across
restarts. The browser keeps its user ID in localStorage. Visible message bubbles
are held in React state; they are not reloaded from the checkpoint on refresh.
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
