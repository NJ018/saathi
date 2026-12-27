# JoySide AI backend

Run commands from this directory so `.env` and relative database paths resolve
consistently. See the [root README](../README.md) for frontend setup.

## Installation and startup

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes --no-deps -r requirements-build.txt
python -m pip install --require-hashes --no-deps --no-build-isolation -r requirements-dev.txt
cp -n .env.example .env
```

Fill in the API keys and stock voice ID in `.env`. Set up
[email sign-in](../README.md#email-sign-in) before testing chat and memories.
Then run:

```sh
python -m uvicorn app.main:app --reload
```

Playing Chess also needs Stockfish, a free program that `bash scripts/install_stockfish.sh`
downloads into `.engines/`. Everything else works without it. See [Chess](../docs/CHESS.md#install-stockfish).

Group Chats pictures need Pillow, which is in `requirements.txt`. An existing
`.venv` needs the two install commands above again to get it. The requirements files are hash-pinned
exports of `uv.lock`; `requirements-build.txt` pins the one build tool (`chess` is published only as source).

The API exposes `GET /health`, `GET /personas`, `GET /profile`, `PUT /profile`,
`POST /chat`, `POST /chat/voice`, and `GET /usage` (today's usage and limits for
the account). Errors return `{detail, code, request_id}`, and each response has an
`X-Request-ID` header. See [response conventions](../docs/API.md#response-conventions). Interactive API documentation is at
`http://localhost:8000/docs`. Profile, chat, and memory routes use the session
cookie issued by `POST /auth/verify-code`. Browser writes include an `Origin`
from `CORS_ORIGINS`.

`GET /personas` returns the five categories with their character entries and
default character keys. A chat turn sends the character key in `persona` and
sends `message` for text or an `audio` file for voice. Older category keys still
resolve to their default characters, using the original saved thread IDs.
Both routes also accept optional `conversation_id`, `remember` (default true),
`voice_replies` (default true), and `save_details` (default false). A conversation
ID isolates each chat within its character. Turning off `remember` uses an
uncheckpointed graph for each turn. An explicit request can still trigger a voice
note when occasional voice replies are off and the character has voice enabled.

Voice Lounge (deferred to a later release) uses the same `POST /chat/voice`
endpoint with an optional `voice_mode` of `companion`, `default`, or `text`. The
catalog reports the configured choices as `lounge_voices`, which is empty unless
`VOICE_LOUNGE_ENABLED` and `TTS_ENABLED` are both on. Omitting the field keeps the chat
endpoint’s occasional voice behavior. Each completed note returns its transcript
along with the reply. Crisis replies stay in text.

`GET /profile` returns `null` until an account has a stored row. A legacy profile
can return a name with `age: null` so the UI can ask for the missing fields.
`PUT /profile` saves `preferred_name`, `age` (an integer in years from 1 to 130),
`preferred_language` (`english`, `hindi`, `hinglish`), optional `gender` (`woman`,
`man`, `nonbinary`, `another`, or `null`), and `hindi_address` (`neutral`,
`feminine`, `masculine`). Profile updates are scoped to the verified account.
Partner requires a saved age of at least 18 on both chat routes, including
legacy requests. Age is self-reported. Old request fields such as `is_adult`,
`user_name`, and `persona_name` are ignored.

Chat returns 403 for a request to a locked character and 404 for an unknown key.
The response includes `reply`, `crisis`, `audio_b64`, `transcript`, and
`ai_notice`. Audio is an MP3 encoded as Base64 when voice is selected.
If speech synthesis fails or returns no audio, the endpoint still returns the
generated text, records usage, and leaves `audio_b64` null. The server logs a
sanitized error type and status for diagnosis.
An explicit request such as "send me a voice note" selects audio for that turn
when the character has voice enabled. Kabir is text-only until you set a
Kabir-specific voice. Crisis responses always stay in text.

Use a stock voice that your ElevenLabs plan permits through the API. Community
Voice Library voices require a paid plan for API use, even if you can preview
them on the website. A `402` response indicates a plan restriction; changing
API keys does not remove it. Check your account's available built-in voices.

## Configuration

| Environment variable | Purpose / default |
| --- | --- |
| `GROQ_API_KEY` | Chat, judge, and speech transcription credentials |
| `ELEVENLABS_API_KEY` | Speech synthesis credentials |
| `DEFAULT_VOICE_ID` | Stock voice used when an enabled character has no voice override |
| `CHARACTER_VOICE_IDS` | JSON object of character keys and stock voice IDs, for example `{"meera":"...","kabir":"..."}` |
| `TTS_ENABLED` | `false`. Spoken replies and Relax narration through ElevenLabs; while off, no request goes to ElevenLabs and voice notes are answered in text |
| `VOICE_LOUNGE_ENABLED` | `false`. The deferred Voice Lounge's reply voices (`lounge_voices`); also needs `TTS_ENABLED` |
| `DATABASE_URL` | `sqlite+aiosqlite:///./saathi.db` |
| `CHECKPOINT_PATH` | `./checkpoints.db`, used in SQLite mode |
| `CORS_ORIGINS` | JSON array, default `["http://localhost:5173"]` |
| `CHAT_MODEL`, `JUDGE_MODEL`, `STT_MODEL`, `TTS_MODEL` | Provider model overrides |
| `LATE_HOUR`, `SESSION_LIMIT` | Partner prompt reminder thresholds |
| `MAX_CHECKER_RETRIES` | Bounded local-review retries, default 1 |
| `AI_NOTICE_EVERY_HOURS` | Reminder interval, default 3 |
| `LOG_LEVEL`, `LOG_FORMAT` | `INFO`, `json` (or `text`). Logs hold metadata only. |
| `DB_AUTO_MIGRATE` | `true`: migrate at startup. `false`: run `python -m app.db.migrate` first. |
| `MAX_REQUEST_BYTES`, `MAX_AUDIO_BYTES`, `MAX_MESSAGE_CHARS` | 1 MiB, 10 MiB, 12,000 |
| `RATE_LIMITS_ENABLED`, `RATE_LIMIT_*` | Per-process limits such as `30/minute`, or `off` |
| `PROVIDER_MAX_RETRIES`, `*_TIMEOUT_SECONDS` | 1 retry; 30 s for Groq, transcription and speech; 8 s for Supabase |
| `USAGE_LIMITS_ENABLED`, `USAGE_DAILY_*`, `USAGE_GLOBAL_DAILY_*` | Daily per-account and all-account provider budgets (UTC); 0 disables one |
| `METRICS_TOKEN` | Enables `GET /internal/metrics` for `Authorization: Bearer <token>`. Empty (default) disables it. Use a long random value. |
| `COST_GROQ_INPUT_PER_MILLION`, `COST_GROQ_OUTPUT_PER_MILLION`, `COST_GROQ_PER_VOICE_NOTE`, `COST_ELEVENLABS_PER_THOUSAND_CHARACTERS` | USD prices for metric cost estimates only. 0 (default) reports cost as null. |
| `GAMES_CHAT_ENABLED`, `GAMES_CHAT_PER_MATCH` | Optional table chat during games: `true`, 50 messages per match (0–200; 0 turns it off). Moves never call a model. |
| `GAMES_TALK_MAX_REPLIES`, `GAMES_TALK_FOLLOW_UPS`, `GAMES_TALK_COOLDOWN` | Table chat with two or more companions: at most 3 replies to a message, 1 of them unasked, with 1 message between unasked replies. Each reply is one model call. |
| `GAMES_TALK_EXTRA_SECONDS`, `GAMES_TALK_CONTEXT_CHARS`, `GAMES_TALK_REPLY_TOKENS` | 10 s for the replies after the first, 4,000 characters of earlier talk, 900 tokens a reply |
| `TRUTH_OR_DARE_EXCHANGE_REQUESTS`, `TRUTH_OR_DARE_FOLLOW_UP_REQUESTS`, `TRUTH_OR_DARE_FOLLOW_UPS`, `TRUTH_OR_DARE_REQUESTS_PER_MATCH` | Truth or Dare companions' lines, each one model call: 3 for a challenge and its answer and reactions (1–3), 2 for each message the user adds after a turn (1–3), 3 such messages a turn (0–10), and 90 lines a match (0–300). [Limits](../docs/TRUTH_OR_DARE.md#limits) |
| `WOULD_YOU_RATHER_VOTE_ATTEMPTS`, `WOULD_YOU_RATHER_REACTION_REQUESTS`, `WOULD_YOU_RATHER_REACTIONS`, `WOULD_YOU_RATHER_FOLLOW_UP_REQUESTS`, `WOULD_YOU_RATHER_FOLLOW_UPS`, `WOULD_YOU_RATHER_REQUESTS_PER_MATCH` | Would You Rather, each request one model call: 2 tries for each companion's choice (1–3), 2 for lines after a reveal (0–3), of which 1 reaction the game plans itself (0–1), 2 for each message the user adds (1–3), 3 such messages a round (0–10), and 120 requests a match (0–400). [Limits](../docs/WOULD_YOU_RATHER.md#limits) |
| `TWENTY_QUESTIONS_ACTION_ATTEMPTS`, `TWENTY_QUESTIONS_HOST_ATTEMPTS`, `TWENTY_QUESTIONS_CLOSING_REACTIONS`, `TWENTY_QUESTIONS_FOLLOW_UP_REQUESTS`, `TWENTY_QUESTIONS_FOLLOW_UPS`, `TWENTY_QUESTIONS_REQUESTS_PER_MATCH` | 20 Questions, each request one model call: 3 tries for each of the companion's turns (1–5), 2 for each answer it writes about its own secret (1–3), its line once the game is over (0 turns it off; 0–3, one at most is said), 2 for each message the user adds (1–3), 3 such messages a turn (0–10), and 100 requests a match (0–400). Answers from a secret's facts and judged guesses make none. [Limits](../docs/TWENTY_QUESTIONS.md#limits) |
| `CHESS_ENGINE_*` | Where Stockfish is and how much CPU, memory and time it may use. [Chess settings](../docs/CHESS.md#settings) |
| `RELAX_HISTORY_DAYS`, `RELAX_IDLE_DAYS` | Relax Together: finished session records kept at most 365 days (1–365); an unfinished session untouched for 7 days (1–30) is closed as ended |
| `RELAX_STORY_DAILY_LIMIT`, `RELAX_STORY_GLOBAL_DAILY_LIMIT`, `RELAX_STORY_DAILY_ATTEMPTS`, `RELAX_STORY_GLOBAL_DAILY_ATTEMPTS`, `RELAX_STORY_SAVED_LIMIT`, `RELAX_STORY_DAYS`, `RELAX_STORY_ATTEMPTS`, `RELAX_STORY_OUTPUT_TOKENS` | Written bedtime stories: 5 delivered per account a day (0 turns writing off), no all-account limit (0); 10 requests per account a day, delivered or not (1–40), which a failure never gives back once Groq was reached, and no all-account limit (0); 10 kept at once for 30 days, 2 writer attempts per story, 3,000 output tokens. Each story is a writer request and a reviewer request. [Stories](../docs/RELAX_TOGETHER.md#written-stories) |
| `RELAX_NARRATION_CHARS` | Longest story narrated in one ElevenLabs request: 4,500 characters (500–9,000) |
| `DIARY_CLOUD_ENABLED` | Offers My Diary's cloud journal: `false` by default, and each account must still turn it on. Entries aren't end-to-end encrypted; do the [checks before production](../docs/MY_DIARY.md#before-production) first. |
| `DIARY_BODY_CHARS`, `DIARY_MAX_ENTRIES`, `DIARY_MAX_BYTES`, `DIARY_IMPORT_BATCH`, `DIARY_MARKER_DAYS`, `DIARY_DISCUSS_CHARS` | 50,000 characters an entry, 1,000 entries and 1 MiB of UTF-8 an account (enforced atomically), 25 entries an import request, deletion markers kept 30 days, 2,000 characters a Discuss excerpt |
| `DIARY_TOTAL_BYTES`, `DIARY_MAX_ACCOUNTS` | Deployment budget for counted diary bytes and the number of accounts using the cloud journal; 0 (default) means no limit. [Sizing](../docs/MY_DIARY.md#limits-and-storage) |
| `RATE_LIMIT_DIARY_SEARCH` | `POST /diary/entries/search` per account |

See [.env.example](.env.example) for every limit and its default, and
[request and usage limits](../docs/API.md#request-and-usage-limits) for behavior.

Conversation checkpoints are scoped by the verified account, character, and optional
conversation ID and persist across restarts. FastAPI hashes session tokens before
storing them in the database. `GET /auth/me` restores the current account and
`POST /auth/logout` revokes the current session.
When conversation memory is enabled, the frontend saves visible messages in this
browser, so saved chats can be reopened from Chats. **Settings → History and memory**
can clear the browser's saved chats. **Manage Memory** and **Memory Lane** manage
saved details separately. Previously written checkpoints remain in server storage.
Turning memory off starts a temporary chat space and uses an uncheckpointed graph.
Usage metadata is still recorded. See [storage and retention](../docs/DATABASE.md).
AI notice timestamps are in process memory and reset on server restart.

## Upgrade existing data

Back up the app database and checkpoint store, then restart the backend. Startup
applies the [Alembic revisions](../docs/DATABASE.md#migrations). To migrate as a
separate step, set `DB_AUTO_MIGRATE=false` and run `python -m app.db.migrate` from
this directory before starting the API. Use `alembic current`, `alembic history`
and `alembic check` to inspect the schema. `alembic check` creates an empty
`alembic_version` table if the database has none. The baseline revision adds `age`, `gender`,
`preferred_language`, and `hindi_address` to `users` and a private-by-default
`is_shared` flag to `saved_memories` on SQLite and PostgreSQL when they are missing.
Revision 0002 adds the `provider_usage_daily` counters table. Revision 0003 adds
the `game_matches`, `game_participants` and `game_moves` tables. Revision 0004
adds the five Group Chats tables; downgrading it deletes every room and group
conversation. Revision 0005 adds `relax_sessions` and `relax_stories`; downgrading
it deletes every Relax Together record and written story. Revision 0006 adds
`diary_entries` and `diary_settings`; downgrading it deletes every cloud diary
entry (download them first). Existing profiles,
auth sessions, saved details, and usage events keep their IDs. The previous
`is_adult` value cannot establish eligibility. Existing accounts complete
onboarding once, with their previous display name used when available.

| Existing category key | Default character | Preserved history key |
| --- | --- | --- |
| `friend` | Aarav (`aarav`) | `friend` |
| `sibling` | Ananya Didi (`ananya`) | `sibling` |
| `parent` | Maa (`maa`) | `parent` |
| `counsellor` | Kabir (`kabir`) | `counsellor` |
| `partner` | Kiara (`kiara`) | `partner` |

The four other characters use their own keys for both saved details and
checkpoints. Existing browser conversations retain their conversation IDs.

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
requiring credentials. They also run the multi-turn scenarios and the game, Group Chats and Relax Together
cases in [eval/](eval/README.md) with scripted models. PostgreSQL connectivity and real provider output require
a separate live check with your configured services.

The suite runs in offline mode (`SAATHI_OFFLINE=1`, set by `tests/conftest.py`): every request that would leave
the machine, SDK retries included, is refused before it is sent, and so is a Groq or ElevenLabs request whenever
that key is empty, in any mode. Processes the tests start inherit it. For browser checks, start a scratch backend
with `python scripts/offline_server.py --data <folder outside the repository>`, which turns offline mode on, puts
the database and checkpoints in that folder, empties the provider keys and Supabase, and prints its settings
before starting. Live evaluations refuse to start in offline mode. [Offline mode](../docs/ARCHITECTURE.md#offline-mode)

Run by path, not by default: `tests/smoke_chess.py` needs Stockfish, and `tests/smoke_postgres.py`,
`tests/smoke_postgres_relax.py` and `tests/smoke_postgres_diary.py` need `SAATHI_TEST_POSTGRES_URL` set to a disposable PostgreSQL database whose
name contains "test" (each test migrates its own schema and drops it). `python scripts/relax_audio.py --check`
checks the committed Relax Together sounds against their manifest (macOS, as it decodes with `afconvert`).
`python scripts/measure_diary_storage.py` measures what cloud diary entries take on a temporary SQLite file, and
with `--postgres URL` on a disposable PostgreSQL database whose name contains "test".

Try `/health`, `/personas`, a normal `/chat`, a Partner turn with a saved age
under 18, and an unknown character. Test a recorded Hindi voice message through the frontend,
check its transcript, and play a spoken response. Keep the same user ID and
persona after restarting the server to check conversation memory.

## Emotional context and saved details

The normal route now combines tentative emotion/intensity/confidence, intent,
language, strategy, safety assessment and the natural reply in one Groq request.
Only the conversational reply is exposed. Deterministic keyword safety handles
obvious crises without a model call; indirect risks are checked in the combined
assessment. Local review catches explicit boundary violations, repetition, stock
phrases, unwanted lists and advice during venting, with a bounded retry. Valid
casual replies bypass the style checks. The model gets the saved name, age band,
reply language, gender (if given) and grammatical form through per-turn runtime
context. Email and exact age stay in the application. Hindi and Hinglish address
defaults to neutral phrasing. [Who is who](../docs/ARCHITECTURE.md#who-is-who) Replies follow an explicit language request or the
language of the user's messages, and fall back to the saved language
([precedence](../docs/ARCHITECTURE.md#companion-response-pipeline)).

Character prompts and multilingual examples live in `app/personas/prompts/characters/`.
To add a character, add its entry to `app/personas/registry.py`, its prompt under
`characters/`, and its portrait under `frontend/public/images/personas/`. Keep the
existing default keys to preserve older chat associations. The
architecture review and limitations are in [conversation-design.md](docs/conversation-design.md).
The independent judge model is retained for experiments but is not on the normal
route. The provider can still fail, and pattern checks do not guarantee semantic
safety. A local, persona-aware fallback prevents malformed metadata leaking.

`save_details` is a separate opt-in, default false, for both JSON and voice forms.
It requires `remember=true`. Enable **Save a few details across chats** under
**Settings → History and memory** to save preferences, goals or events across chats with
that companion. A maximum of two short exact user quotes can be proposed per
turn. Quotes are filtered, deduplicated, capped and expire after 90 days by
default. Candidate filters screen for sensitive details. Saved memories contain
quoted facts. The main chat history and checkpoints are separate records.

Memory Lane and Manage Memory list one character's saved details and let the
account owner write, edit, keep (30, 90 or 365 days), share or delete them,
export them, or pause saved details on every device. Sharing makes the detail
available as context to the account's other characters while both memory
settings are on. Every change raises a per-account generation, so a chat turn
already running saves nothing it captured ([Memory Lane](../docs/MEMORY_LANE.md)).
Only details that match the message are sent, plus up to two "how you like to
talk" details.
Making a detail private stops retrieval for other characters on later turns.
Earlier messages may still contain details discussed at the time. Disabling
consent stops use and saving while existing details stay available for review.
The API scopes all saved-detail operations to the signed-in account.

- `GET /memories?persona=...` lists unexpired details.
- `POST /memories` writes one, and `PATCH /memories/{id}` edits or keeps one
  against the `version` the user saw.
- `PUT /memories/{id}/sharing` takes `{ "persona": "aarav", "shared": true }`
  to share a saved detail, or `false` to make it private again.
- `DELETE /memories/{id}` removes one detail, with JSON `{ "persona": "friend" }`.
- `DELETE /memories` removes all for that persona, with the same JSON body, and
  `POST /memories/forget-all` removes every saved detail of the account.
- `GET /memories/summary`, `GET /memories/export` and `GET`/`PUT /memories/settings`
  give counts, a JSON export and the account-wide pause. [API](../docs/API.md#routes)

Additional optional environment controls:

| Variable | Default |
| --- | --- |
| `HISTORY_MESSAGE_LIMIT` | 12 |
| `HISTORY_CHAR_BUDGET` | 12000 |
| `MAX_TURN_OUTPUT_TOKENS` | 1600 |
| `CONVERSATION_TIMEZONE` | Asia/Kolkata |
| `MEMORY_MAX_ITEMS` / `MEMORY_CONTEXT_ITEMS` | 20 / 4 |
| `MEMORY_TTL_DAYS` | 90 |
| `MEMORY_KEPT_ITEMS` / `MEMORY_ACCOUNT_KEPT_ITEMS` | 50 / 300 |

Voice delivery adjusts bounded speed and stability by persona and tentative text
context. Low-confidence estimates keep a neutral delivery. Multilingual v2 uses
supported speed/stability controls; other configured models get only conservative
shared controls. Punctuation supplies pauses, emojis are removed from spoken
text, and the transcript is not treated as reliable evidence of vocal emotion.
No new API providers, subscriptions or infrastructure are required.

For a small synthetic live evaluation using your existing Groq quota:

```sh
python -m eval.run --live --limit 10 --output /tmp/saathi-eval.json
python -m eval.run --live --suite scenarios --limit 134 --output /tmp/saathi-scenarios.json
```

Offline tests use no paid services. Live results report same-input persona
variation, tentative context, request count, tokens and latency. Human review is
still required for naturalness, cultural fit and emotional appropriateness.
