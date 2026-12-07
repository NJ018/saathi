# Saathi

Saathi is a React and FastAPI chat app with five AI personas: friend, elder sibling,
parent, counsellor, and partner. It supports text messages, voice transcription,
occasional spoken replies, and conversation memory. The partner persona requires
the user to select the adult checkbox.

The AI pipeline checks for crisis messages, identifies an emotional support
strategy, drafts a reply, checks it, and retries or falls back when necessary.
Crisis replies use a fixed message and are never sent as audio.

## Run locally

Use Python 3.13 or newer and a Node.js version supported by the Vite dependency.

Start the backend in one terminal:

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
```

Edit `backend/.env`: set `GROQ_API_KEY` for chat, judging, and transcription;
set `ELEVENLABS_API_KEY` and `DEFAULT_VOICE_ID` to a stock ElevenLabs voice for
spoken replies. Then start the API from `backend/`:

```sh
python -m uvicorn app.main:app --reload
```

Start the frontend in another terminal:

```sh
cd frontend
npm install
cp .env.example .env
npm run dev
```

Open `http://localhost:5173`. API documentation is at
`http://localhost:8000/docs`, and `/health` returns `{"ok": true}`.
If Vite uses another port, add that origin to `CORS_ORIGINS` in the backend env.

The app frontend lives in `frontend/`. The separate `saathi/` directory contains
an unused Vite starter.

## Storage

By default, SQLite stores app data in `backend/saathi.db` and conversation
checkpoints in `backend/checkpoints.db`. Keep both files to retain usage records
and conversation history across server restarts. Paths are relative to the
backend process's working directory.

PostgreSQL is also supported. See [backend setup](backend/README.md) for its
configuration and the existing-table upgrade behavior.

## Checks

```sh
cd backend
source .venv/bin/activate
python -m pytest
```

Tests use fake model and voice responses and temporary SQLite databases. They
cover the API contract, safety routing, checker retries and fallback, voice
eligibility, audio encoding, usage logging, and memory after reopening the app.
They do not call paid APIs.

```sh
cd frontend
npm run build
```

For a live smoke test, chat with each persona, try an unknown persona through
`/docs`, confirm partner returns 403 when `is_adult` is false, record a voice
message, and play a spoken reply. Restart the backend and continue the same
conversation to check provider-backed memory behavior. Recording requires
microphone permission and localhost or HTTPS.

The [build guide](guide.md) describes the implementation stages. The
[evaluation plan](backend/eval/README.md) covers later model-quality evaluation;
those evaluation datasets and runners have not been built yet.

## Conversation quality and memory

The companion now combines emotional context and reply generation into one
normal model request, with distinct persona prompts and English/Hindi/Hinglish
examples. Emotions are tentative estimates; venting and advice requests receive
different strategies. Local review checks repetition, generic reassurance and
explicit boundary violations. Voice delivery varies conservatively with persona
and context. No new API provider or paid infrastructure was added.

Cross-chat saved details are optional and off by default. Enable **Save a few
details across chats** under Preferences, and use Manage Memory to review or
forget them. Memory-off turns use a graph without checkpoints. See the
[architecture review](backend/docs/conversation-design.md) and
[backend configuration](backend/README.md) for retention, consent and limits.
