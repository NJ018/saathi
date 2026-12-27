# JoySide AI

JoySide AI is an AI companion platform, a React and FastAPI app with nine AI companions across Friend,
Elder Sibling, Parent, Counsellor, and Partner. It supports text, voice notes,
and character-specific conversation history. Partner companions require a saved
profile with a self-reported age of 18 or above.

JoySide AI was called Saathi until 27 December 2026. Internal identifiers such as
storage keys, cookie and header names, environment variables and `backend/saathi.db`
keep the old name on purpose, so existing sessions and data keep working
([rebranding](docs/REBRANDING.md)).

The AI pipeline checks for crisis messages, identifies an emotional support
strategy, drafts a reply, checks it, and retries or falls back when necessary.
Crisis replies use a fixed message and are never sent as audio.

## Project documentation

Read the [development rules](AGENTS.md), [project status](docs/PROJECT_STATUS.md),
and [handoff](docs/HANDOFF.md) at the start of development.

- [Architecture](docs/ARCHITECTURE.md) and [feature inventory](docs/FEATURES.md)
- [Database and storage](docs/DATABASE.md) and [API and integrations](docs/API.md)
- [Chess](docs/CHESS.md): the engine, levels, rules and licences
- [Decision records](docs/DECISIONS.md) and [development changelog](docs/CHANGELOG.md)

## Run locally

Use Python 3.13 or newer and a Node.js version supported by the Vite dependency.

Start the backend in one terminal:

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes --no-deps -r requirements-build.txt
python -m pip install --require-hashes --no-deps --no-build-isolation -r requirements-dev.txt
cp -n .env.example .env
```

In `backend/.env`, set `GROQ_API_KEY` for chat and transcription. Spoken
replies and Relax narration are off for the first release; to turn them on, set
`TTS_ENABLED=true` with `ELEVENLABS_API_KEY` and `DEFAULT_VOICE_ID`, and
`CHARACTER_VOICE_IDS` to assign individual stock voices. Voice Lounge is
deferred to a later release and stays hidden unless `VOICE_LOUNGE_ENABLED=true`
is set here and `VITE_VOICE_LOUNGE_ENABLED=true` in `frontend/.env`
([details](docs/VOICE_LOUNGE.md)). To sign in locally,
configure [email sign-in](#email-sign-in) and set `AUTH_COOKIE_SECURE=false`.
Then start the API from `backend/`.

```sh
python -m uvicorn app.main:app --reload
```

To play Chess, also run `bash scripts/install_stockfish.sh` once from `backend/`. It
downloads [Stockfish](docs/CHESS.md#install-stockfish); nothing else needs it.

Start the frontend in another terminal:

```sh
cd frontend
npm install
cp -n .env.example .env
npm run dev
```

Open `http://localhost:5173`. API documentation is at
`http://localhost:8000/docs`, and `/health` returns `{"ok": true}`.
If Vite uses another port, add that origin to `CORS_ORIGINS` in the backend env.

The app frontend lives in `frontend/`. The separate `saathi/` directory contains
an unused Vite starter.

## Email sign-in

1. Create a Supabase project with the Email provider, email confirmations, and
   new user sign-ups enabled. Set the project Site URL to the frontend URL.
   Set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` in `backend/.env` using
   your project URL and publishable key.
2. In Supabase, go to **Authentication → Emails → SMTP Settings** and configure
   custom SMTP. New Free projects need custom SMTP to edit email templates.
   [Supabase SMTP setup](https://supabase.com/docs/guides/auth/auth-smtp)
   [Free-tier template policy](https://supabase.com/changelog/46599-changes-to-email-template-customisation-on-free-tier)
3. Put `{{ .Token }}` in both the **Confirm sign up** and **Magic link or OTP**
   email templates and remove the confirmation link from those templates.
   [Supabase email templates](https://supabase.com/docs/guides/auth/auth-email-templates)
4. Open JoySide AI and choose **Sign in** or start a chat. Enter an email address and
   the code delivered to it. The browser keeps its session for 30 days by
   default. After OTP verification, set a preferred name, age and conversation
   language. Gender is optional. Choose neutral, feminine or masculine address
   for Hindi and Hinglish. If you give a gender, it's sent to the chat model with your
   messages so companions refer to you correctly. Use **Settings → Profile and language** to update these fields.
   The dashboard opens after sign-in and profile setup. Choose a character
   directly under **Your companions**. Adults can choose which partner appears
   on this device under **Settings → Companions → Partner companion**.

Chats and preferences saved by the anonymous prototype stay under their original
browser keys. Signed-in accounts start with their own history.

### Public deployment

The supported production setup is two containers (Caddy with the built app, and the backend) with
Supabase and Groq managed elsewhere. [Deployment](docs/DEPLOYMENT.md) is the runbook: configuration,
the explicit migration step, the deletion ledger, backups, health checks and troubleshooting. It hasn't
been deployed anywhere yet. What it sets up:

- Serve the frontend and API on one HTTPS origin. Build the frontend with
  `VITE_API_URL=/api`. Route `/api/*` to FastAPI with `/api` stripped from the
  forwarded path, and preserve the original `Origin` header and cookies.
  Serve the frontend's `index.html` for app routes such as `/chats` and `/settings`.
- On the backend, set `AUTH_COOKIE_SECURE=true` and set `CORS_ORIGINS` to the
  exact public frontend origin, for example `["https://joyside-ai.example.com"]`.
  Set `DATABASE_URL` to a persistent, private PostgreSQL database to share sessions,
  checkpoints, and saved details across restarts. If you use Supabase Postgres
  for app data as well as Auth, keep JoySide AI’s tables outside the public Data API.
- Configure OTP expiry, send limits, and custom SMTP in Supabase. Apply a
  per-client rate limit to the public OTP routes at the reverse proxy or hosting
  edge. FastAPI also applies per-process limits. Run Uvicorn with
  `--proxy-headers --forwarded-allow-ips=<proxy address>` so they see client
  addresses. Use a verified sender domain and keep provider credentials on the backend.
- Set the `USAGE_GLOBAL_DAILY_*` budgets in `backend/.env` to match your Groq and
  ElevenLabs plans. See [request and usage limits](docs/API.md#request-and-usage-limits).
- Check `/api/health/ready`, send a real code to Gmail, and verify that the browser
  stays signed in after reopening the site and after restarting FastAPI.

## Storage

By default, SQLite stores profiles and app data in `backend/saathi.db` and
conversation checkpoints in `backend/checkpoints.db`. Keep both files to retain
these records across restarts. Startup applies versioned Alembic migrations
to the application tables without rewriting existing rows. Back up both files
before upgrading. See [migrations](docs/DATABASE.md#migrations). Legacy
category chats and saved details reopen under the corresponding default
character. Paths are relative to the backend process's working directory.

PostgreSQL is also supported. See [backend setup](backend/README.md) for its
configuration and the existing-table upgrade behavior.

## Checks

```sh
cd backend
source .venv/bin/activate
python -m pip install --require-hashes --no-deps -r requirements-build.txt
python -m pip install --require-hashes --no-deps --no-build-isolation -r requirements-dev.txt
python -m pytest
```

Tests use fake model and voice responses and temporary SQLite databases. They
cover the API contract, safety routing, checker retries and fallback, voice
eligibility, audio encoding, usage logging, memory after reopening the app, turn
retries and overlap protection, 143 multi-turn conversation scenarios, and the
Tic-Tac-Toe (every reachable game against Hard), Ludo and Chess engines, match API
and reactions. They do not call paid APIs: credentials in `backend/.env` are ignored,
and a test that tries to use the network fails. Chess is tested with a stand-in for
Stockfish; `python -m pytest tests/smoke_chess.py` tries the real one.

```sh
cd frontend
npm run build
npm test
```

GitHub Actions runs the same checks on every pull request into `main` and every
push to it. See [continuous integration](docs/CI.md).

For a live smoke test, finish OTP onboarding, switch between the two friends,
confirm that a profile under 18 receives 403 for a Partner turn, and record and
play a voice note. Stop the backend while a reply is pending to see the retry
state, then restart it and press **Retry**. Restart the backend and reopen an earlier conversation.
In **Play Together**, play Tic-Tac-Toe, Ludo, Chess, Quiz Battle, Truth or Dare, Would You Rather and 20 Questions to a result, pause a match,
reload, and resume it from **Saved matches**.
Recording requires microphone permission and localhost or HTTPS.

See the [project status](docs/PROJECT_STATUS.md) for the audit baseline and the
[evaluation runner](backend/eval/README.md) for model-quality evaluation.

## Play Together

Tic-Tac-Toe and Chess are playable against any eligible companion, and Ludo against
one to three of them, at four difficulty levels. The server runs the rules, rolls
Ludo's dice and plays the companions with local engines ([Stockfish](docs/CHESS.md)
in Chess), saves every match, and keeps a record of completed games. Gameplay and reactions make no paid API calls.
Messages the user sends in table chat go to the companion model and count toward
the daily chat limit (`GAMES_CHAT_PER_MATCH`, default 50 per match). Companions at
the same Ludo table hear each other, and each reply counts once. In
[Truth or Dare](docs/TRUTH_OR_DARE.md), with one to three companions, the server runs
the turns and picks prompts, and each companion line is one chat turn within the
`TRUTH_OR_DARE_*` limits. In [Would You Rather](docs/WOULD_YOU_RATHER.md), every
companion chooses at once, each choice and its reasons one chat turn within the
`WOULD_YOU_RATHER_*` limits, and nobody's choice shows until all are in. In
[20 Questions](docs/TWENTY_QUESTIONS.md), the user and one companion each keep a secret word
from one category and take turns guessing the other's, with 20 attempts each. The server
keeps the counts, judges guesses and answers from the companion's secret's facts where it
can; each of its questions or guesses is one chat turn within the `TWENTY_QUESTIONS_*` limits. In [Love Talk](docs/LOVE_TALK.md), an adult and their Partner companion each choose an answer to a
romantic scenario from one of six modes, unseen until both are in, then talk it over; the partner's
choice is one chat turn within the `WOULD_YOU_RATHER_*` limits. See [game architecture](docs/ARCHITECTURE.md#play-together-games) and
[game API](docs/API.md#game-contracts).

## Conversation quality and memory

The companion now combines emotional context and reply generation into one
normal model request, with distinct character prompts and English, Hindi and
Hinglish examples. Companions reply in the language the user writes (English,
Roman Hinglish or Hindi in Devanagari), follow an explicit request such as
"reply in English", and keep the conversation's language for a brief "ok". The
saved language is the fallback when a message shows none. Each turn shows the
model only the companion's example in that language. Local review checks explicit boundary violations and applies
style checks to other intents while preserving valid casual drafts. Voice
delivery varies with the character and context.

Cross-chat saved details are optional and off by default. Enable **Save a few
details across chats** under **Settings → History and memory**. Each detail starts
private to its character. Use **Memory Lane** or **Manage Memory** to write a
detail yourself, edit, keep, share, make private, export or forget details, or
pause them on every device. Memory Lane also keeps a personal scrapbook (events,
goals, achievements, keepsakes and favourite chat moments) on this device only;
companions never see it ([Memory Lane](docs/MEMORY_LANE.md)). Conversation history stays scoped to its
character. Memory-off turns use a graph without checkpoints. See the
[architecture review](backend/docs/conversation-design.md) and
[backend configuration](backend/README.md) for retention, consent and limits.

## Licence

JoySide AI is licensed under the [GNU General Public License, version 3](LICENSE),
because its Chess game uses python-chess. Stockfish, installed separately, has the
same licence. See [what that means](docs/CHESS.md#licences).
