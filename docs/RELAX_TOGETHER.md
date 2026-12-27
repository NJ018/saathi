# Relax Together

**Status (23 December 2026): all eight activities work, built on `feature/relax-together` from `d806c4f` as `c8645b4` and merged into `main` at `2f020e9`, where CI [passed](https://github.com/NJ018/saathi/actions/runs/51338792323) all three jobs.** The design was approved on 23 December (migration `0005_relax_sessions`, two tables). Everything below is in the source and covered by tests, and the browser check in [Verification](#verification) ran against a real backend on a scratch database in offline mode. Written stories and companion replies were [evaluated once with Groq](#live-evaluation-23-december-2026). Not yet done: a person listening to the sounds, a native-speaker review of the Hindi and Hinglish text, a person reading the live texts, and any ElevenLabs run ([human review](RELAX_REVIEW.md)).

## The activities

| Activity | Settings (default) | Timer | Model calls |
| --- | --- | --- | --- |
| Guided breathing | 1–30 min (5); breathe in 3–8 s (4), out 4–10 s (6), out never shorter than in, no holds | Session length | None |
| Bedtime stories | A curated story, or one written on request | None; a page bookmark | None to read; 2 to write one |
| Ambient sounds | One of six sounds; no timer, or 5–180 min | Optional | None |
| Guided relaxation | One of five scripts; 3, 5 or 10 min | Session length | None |
| Gratitude reflections | One of 18 prompts | None | None, unless the user shares |
| Quiet conversation | No timer, or 5–120 min | Optional | 1 per message |
| Focus sessions | 5–120 min (25); optional background sound | Session length | None |
| Study Together | Focus 10–60 min (25), short break 3–15 (5), long break 0 or 10–30 (15), 1–8 rounds (4), chime | One timer per phase | None |

- **Breathing.** The phase and circle come from elapsed time, so they never drift. Reduced motion keeps the circle still, marks breathing in and out with solid and dashed lines, and keeps every control. "Stop if you feel dizzy or uncomfortable" is always shown. An optional checkbox announces each breath to screen readers.
- **Stories.** Paged reading (two paragraphs a page), a bookmark saved with the session, a "Read in" language choice, and reading aloud ([Narration](#narration)).
- **Guided relaxation.** Ten steps a script, spread over the chosen length with at least 15 s between steps. The current step comes from elapsed time. "Skip to the next step" moves ahead without touching the timer. "Read steps aloud" uses the device's own voice, each step once as it begins and only while the timer runs.
- **Gratitude.** The text box never saves by itself. "Save to My Diary" writes one diary entry tagged `gratitude` to the device journal (`saathi_diary:<account-id>`) through [the shared journal module](MY_DIARY.md#other-features), exactly as typed, and updates that same entry if saved again; if the journal on this device can't be read, it refuses instead of overwriting it. The page says the reflection stays in this browser. "Share with {companion}" shows the exact words in a confirmation first; only "Share it" sends them, once, as a temporary chat message.
- **Quiet conversation.** The companion keeps the user company; sitting quietly is fine. Messages go through the checked chat pipeline as temporary chat. The page says nothing is saved and a reload may lose the conversation. Companions never write unprompted. On your own, it is the scene and an optional timer.
- **Focus.** An optional intention stays in this browser under the session's ID, only until the session is over, and is never sent to JoySide AI. A background sound can play under the timer.
- **Study Together.** The next phase starts only when the user presses its button; a break can be skipped and the long break after the last round is optional. Focus and break time are counted separately. A round whose timer ran out while JoySide AI was closed adds its time but isn't counted as completed ("away" rounds).

## Session engine

One row per session in `relax_sessions`, one engine for every activity ([engine.py](../backend/app/relax/engine.py), pure functions that take `now`).

```text
ready ──start──▶ running ◀──pause/resume──▶ paused
                    ├──timer reaches zero──▶ completed (timer, or away if closed more than 60 s late)
                    ├──finish (self-paced)─▶ completed (user)
                    └──end────────────────▶ ended (early)
Study Together:     running ──phase ends──▶ waiting ──next──▶ running
An open session untouched for RELAX_IDLE_DAYS (7) is ended (idle) when next read.
```

- **Timestamps, not ticks.** `phase_ms`, `elapsed_ms` and `running_since` describe the current phase. Pausing folds the running interval into `elapsed_ms`. The page anchors the server's `elapsed_ms` to the moment the response arrived, so the device's clock doesn't matter, and its interval only repaints. When its countdown reaches zero it sends one `complete`, which only asks the server to look: the server records completion at the due time if its own clock has reached it, and otherwise records nothing and answers with the time still left, from which the page counts on. A `complete` never adds time, advances a Study Together phase or finishes more than one round, however early, late or often it arrives. A sleeping device holds timers back, so the page also looks at its clock every 2 s, which sends nothing until the due time has passed.
- **Idle sessions.** An unfinished session is closed as `idle` only when nothing in it is due and no action has touched it for 7 days. Quiet conversation messages don't count as actions, so a Quiet conversation used for a week without pressing Pause, Resume or End would be closed. Its messages are in the page only, so nothing is lost.
- **Restoring.** Reading a session reconciles it first, with no background worker or polling. A timer that ran out while the page was closed is closed at its due time and mentioned once. Study Together closes only the phase that was running, then waits.
- **Terminal states.** `completed` and `ended` never reopen; restart resets a running session in place and never duplicates history. Ending a session that never started removes it.
- **Concurrency.** An ORM version column: a stale action gets 409 `version_conflict` with the latest session, which the page adopts. Repeating an action that already happened returns the current state. `request_id` is unique per account, so a retried create returns the first session. One unfinished session per account: a unique `(user_id, open_slot)` in the database (`open_slot` is 1 while open, NULL after) and the same check in the service. Starting another activity offers Resume or End first.
- **Settings and scenes.** Changing the scene, sound or story language is a PATCH with the version; it never touches the timer or creates a session. Browsing the library makes two requests (`/relax/catalog`, `/relax/sessions/current`) and creates nothing.
- **Other tabs.** A BroadcastChannel `saathi-relax:<account-id>` carries content-free notices; other tabs refetch, and every tab refetches when it becomes visible. A tab that starts sound tells the others to pause theirs ("Paused because sound started in another tab"). No WebSockets, Redis or polling.

## Content

Curated content is JSON beside its loader in [backend/app/relax/content/](../backend/app/relax/content/), validated at startup and in tests: unique IDs, every language present, story length 250–650 words in English with the other tellings no shorter than 70% of it, steps at least 15 s apart, and Devanagari only in Hindi text. The page reads it through `GET /relax/catalog` and `GET /relax/stories/{id}`. The server checks every story, script and sound ID a session names.

| Content | Amount | Languages |
| --- | --- | --- |
| Bedtime stories | 20 originals in six categories (adventure 4, animals 4, nature 3, fantasy 3, cozy 3, village 3) | English and Roman Hinglish for all; Devanagari Hindi for 6 (banyan-visitors, lantern-fireflies, little-elephant-river, nani-garden, rainy-library, slow-tortoise-moon) |
| Relaxation scripts | 5 × 10 steps (body check-in, shoulders and posture, quiet lake, evening wind-down, busy-day pause) | English, Hinglish, Hindi |
| Gratitude prompts | 18 | English, Hinglish, Hindi |
| Cues and labels | 18 | English, Hinglish, Hindi |
| Encouragement lines | 9 companions × 4 moments × 2 lines = 72 (216 texts across the three languages) | English, Hinglish, Hindi |

All of it was written for this project. **It needs a fluent reader of Hindi and Hinglish before release** ([checklist](#language-review-checklist)). When a story has no Hindi telling, the page says so and offers the languages it has; it never switches language silently, and the server refuses a Hindi request for it (422 `language_unavailable`).

## Written stories

Only on request, from fixed choices: one of 8 themes (forest, sea, moon, rain, garden, mountain, train, animal friend), short (250–450 words) or medium (400–650), the session language, and optionally an eligible companion's storytelling style. No free text reaches the model, and private chats, memories, the diary and groups are never read to personalise a story. [relax_stories.py](../backend/app/services/relax_stories.py), [stories.py](../backend/app/relax/stories.py).

1. A repeated `request_id` returns the first result and calls nothing.
2. Fixed choices and eligibility are checked; writing must be on and the account must have room (10 kept at once).
3. Budget is reserved, after checking the token budget: one attempt from the daily attempt allowance (`RELAX_STORY_DAILY_ATTEMPTS`, 10 per account), one story from the daily story allowance (`RELAX_STORY_DAILY_LIMIT`, 5) and one chat turn.
4. A `pending` row is committed, so a second request with the same ID can't start another generation (PostgreSQL smoke: five at once write one story).
5. With no transaction open, the writer answers once, and once more if the local checks (shape, length, script, links or assistant text) fail. A separate reviewer, not the chat crisis check, then reads **the whole story** as JSON, title included, and must answer exactly `ACCEPT`; any other answer, an empty one or a timeout means it isn't shown. Its policy assumes the listener may be a young child at bedtime. Two requests normally, never more than three before the SDK's own retries.
6. Only an accepted story is saved with its text, for 30 days. A declined, malformed or unreviewed story keeps no text and shows nothing. The reply names a curated story in the same language, close to the theme, and the page offers "Read “…” instead". A story whose record was deleted while it was being written is dropped.
7. Usage is kept apart from results. The tokens the models report are always recorded. Once any request has been sent, the attempt and the chat turn stay used, whatever happened next, because a request that failed or timed out may still be billed; only a generation that sent nothing gives them back. The story allowance counts stories delivered, so it is given back when nothing is shown. Failures therefore can't buy unlimited requests: at most 10 attempts per account a day, each at most three requests before SDK retries. `RELAX_STORY_GLOBAL_DAILY_ATTEMPTS` can cap all accounts together.

A story can be deleted at once from the setup dialog. An expired or deleted story is never returned or narrated. A session whose story is gone keeps its record and shows "This story isn't available any more" with a way to finish; a new session can use a curated story or write another. Story text is never copied into sessions, memories or checkpoints.

## Narration

Reading aloud never starts by itself.

- **This device's voice** (`speechSynthesis`): free, no request to JoySide AI. Only voices that run on the device (`localService`) are used. Some browsers also list online voices that send the text to the browser maker, and those are never chosen, not even as a fallback. Offered only when the device has a voice of its own for the language; many have no Hindi voice. When there's none, the page says so, the text stays readable and the companion narration below is still offered where it is set up. Voices that load late are picked up. Used for stories ("Read this page aloud") and relaxation steps.
- **A companion's voice** (ElevenLabs, `eleven_multilingual_v2`): one request for the whole story, by server-authorised story ID; there is no endpoint that speaks arbitrary text. Offered only while `TTS_ENABLED` is on (off for the first release, 26 December) and a key and default voice are configured. The text is checked and the full character count reserved against `USAGE_DAILY_TTS_CHARACTERS` (5,000) before the call; at most `RELAX_NARRATION_CHARS` (4,500). A companion without a voice of its own, such as Kabir, is read by the default narrator, and Partner companions keep their adult-only check. Audio is kept in the open page and in the server process's memory for an hour (at most 24 readings and 48 MB), so replaying, pausing and seeking cost nothing; it is never written to disk or the database. The cache is per process: a restart or another worker starts empty. It is keyed by account, story, language and voice, and every request checks ownership, expiry and the companion rule before looking. The same reading asked for twice at once is synthesized once. Audio for a story deleted or expired while it was being made is thrown away, though its characters stay counted, since they were sent. If narration fails, the budget is released and the text stays readable.
- The story player has no background sound, so narration and ambient sound never play together in one session.

## Ambient sounds

Six original loops, synthesised by [relax_audio.py](../backend/scripts/relax_audio.py) from seeded noise, filters and simple models of drops, crackle and bird calls. It uses only the Python standard library, plus macOS `afconvert` to encode AAC; no recordings, samples or downloads, and no runtime dependency. Two runs give byte-identical files. The files and [manifest.json](../frontend/public/audio/relax/manifest.json) are in `frontend/public/audio/relax/` (2.4 MB in all), licensed like the rest of JoySide AI (GPL-3.0) with no attribution needed. `python scripts/relax_audio.py --check` re-checks them.

| Sound | File | Length | Size | Peak dBFS | RMS dBFS | Quietest 100 ms | Seam ratio |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Gentle rain | rain.m4a | 45 s | 364 KB | −12.0 | −24.6 | −26.2 | 0.73 |
| Forest | forest.m4a | 60 s | 485 KB | −13.5 | −29.5 | −36.5 | 0.67 |
| Ocean waves | ocean.m4a | 60 s | 485 KB | −7.0 | −24.1 | −29.1 | 0.54 |
| Fireplace | fireplace.m4a | 45 s | 364 KB | −12.5 | −27.1 | −30.6 | 1.12 |
| Soft wind | wind.m4a | 60 s | 485 KB | −10.5 | −25.1 | −29.5 | 0.66 |
| Brown noise | brown-noise.m4a | 30 s | 243 KB | −8.6 | −22.1 | −24.0 | 1.14 |

Figures are for the decoded files (AAC-LC 64 kbit/s mono, 44.1 kHz). Limits: peak below −1 dBFS, RMS between −34 and −18, no 100 ms window below −55 (no dropouts), no clipping, DC offset under 0.005, the jump across the loop seam under twice the typical sample-to-sample change, and the two ends within 6 dB of each other. **These are programmatic checks only. Nobody has listened to the files.**

Playback ([audio.js](../frontend/src/lib/relax/audio.js)): nothing is fetched or played until Play is pressed, including after a restore. The file is decoded once and looped with Web Audio between the encoder's priming and padding, so AAC's silence doesn't break the loop. Controls: play, pause, resume, stop, volume, mute, choice of sound, and a timer that stops the sound when the session ends. Volume and mute are kept in `saathi_relax:<account-id>`. Leaving the player, ending the session or a failed load releases the source and the audio context.

### Listening checklist

The checklist for a person listening to the six sounds is in [RELAX_REVIEW.md](RELAX_REVIEW.md#ambient-sounds). Record who listened, on what, and the date, in the manifest's `human_listening_review` field.

## Companions

- **Solo:** no companion and no model.
- **Presence:** the portrait and short lines written in advance, at the start, at a break, at the end, or on "A word from {companion}". The server picks them, avoiding recent ones, and stores only the line's ID. Lines avoid pressure, guilt and dependency; Papa and Maa use the profile's child word, and Hindi forms follow each companion's own gender, never a guess about the user's. "Words of encouragement" can be switched off per session.
- **AI, only on request:** a Quiet conversation message, a shared reflection, "Ask {companion} for a few words" (a server-written cue about the session, no user text), a written story or narration.
- Eligibility is checked again when a session is restored and before every provider call; Partner companions stay adult-only. If a companion stops being eligible, the session continues on its own.
- The companion's turn adds a short Relax setting to the prompt (`TurnContext.setting`): short calm replies, a quiet pause is fine, it can't see or change the timer or sounds, and it isn't medical care.

### Requests to paid providers

| Action | Requests |
| --- | --- |
| Open Relax Together, choose a scene, settings or companion, restore, history, statistics | 0 |
| Breathing, relaxation, ambient sound, gratitude, focus, Study Together, curated stories | 0 |
| Encouragement lines, timers, completion, reading aloud on this device | 0 |
| Quiet conversation message, shared reflection, "a few words" | 1 chat turn (the usual local review may retry once) |
| A crisis message | 0: JoySide AI's fixed support reply |
| Write a story | 2 (writer and reviewer), at most 3 |
| Narrate with a companion's voice | 1 ElevenLabs request; a replay is free |

The browser check confirmed the zero-request rows: in [offline mode](ARCHITECTURE.md#offline-mode), which refuses every request leaving the machine, every deterministic flow ran without error and no refusal was logged for any of them.

## Privacy and retention

| Data | Where | Kept |
| --- | --- | --- |
| Session records (activity, scene, companion key, language, timer figures, status) | `relax_sessions` | Until deleted, at most `RELAX_HISTORY_DAYS` (365); removed at startup |
| Written stories (title and paragraphs of accepted stories only) | `relax_stories` | 30 days, or until deleted; a declined request keeps a row with no text for a day |
| Gratitude reflections | Browser diary `saathi_diary:<account-id>` | Until deleted in My Diary |
| Focus intentions | Browser `saathi_relax:<account-id>` | Only while their session is unfinished: removed when it completes, ends, is deleted or is closed by the server, and stale ones are removed whenever the page learns which session is open |
| Encouragement lines already shown, volume and mute, the open session's ID | Browser `saathi_relax:<account-id>` | Shown-line counts for the latest 10 sessions; the ID until the next visit reads it |
| Quiet conversation | The open page only | Until it's closed or reloaded |
| Narration audio | Server memory and the open page | An hour at most |

- Session `config` and `state` hold settings and progress only, never reflection text, intentions or conversation. History and statistics are counted from those records; "Focus time" is timer time, not proof of attention.
- Logs hold IDs, activity names, outcomes, counts and tokens, never story text, messages, reflections or intentions (tested with `caplog`).
- Quiet conversation and shared reflections use the uncheckpointed graph: no checkpoint, no saved details, no memory retrieval, nothing in groups or table talk.
- **Deleting.** "Delete" on a record or "Delete all history" removes rows from the database at once; an unfinished session stays until it is ended. Deleting a story removes its row and any cached audio. Database backups made before a deletion still hold the rows until those backups expire. Text already sent to Groq or ElevenLabs for a story, reply or narration is governed by those providers' own retention, which JoySide AI can't delete.

## Language

The session language is chosen in setup (defaulting from the account preference) and never changes the account preference. A session keeps it from start to end, apart from a story's explicit "Read in" choice (the API also accepts an explicit change for relaxation and gratitude, which the page doesn't offer; other activities get 422). Companion replies follow the chat pipeline's usual reply-language rules. No request is made to detect a language.

## Frontend

- **Library** ([RelaxTogether.jsx](../frontend/src/components/relax/RelaxTogether.jsx)): the featured breathing activity, a Resume card when a session is open, a notice for a session that finished while away, the five scenes, eight activity cards with no Preview labels, and "Your Relax history".
- **History** ([RelaxHistory.jsx](../frontend/src/components/relax/RelaxHistory.jsx)): loaded only when "Show history" is pressed. Totals (completed, ended early, focus time, relaxation time) and records 20 at a time with "Show older sessions". Each record can be deleted after confirmation; "Delete all history" asks first and keeps an unfinished session. The 365-day limit is stated.
- **Setup** ([RelaxSetup.jsx](../frontend/src/components/relax/RelaxSetup.jsx)): one dialog for the scene, language, companion (eligible ones only), encouragement switch and the activity's settings, with stories and sounds chosen inside it.
- **Player** ([RelaxPlayer.jsx](../frontend/src/components/relax/RelaxPlayer.jsx)): the scene behind the activity, the companion's line, Pause, Resume, Restart and End (confirmed), and a side panel for the scene and companion. **Zen mode** hides the side panel, the header and the app's navigation; Esc or "Show controls" brings them back, and focus moves between the two buttons.
- **Accessibility:** labelled controls, visible focus rings, keyboard use, live regions for steps and conversation, reduced motion from the device or the page's own switch, 16 px inputs on phones, dark mode.

## API

All routes need a signed-in account and are scoped to it; another account's session or story is 404. Details: [API](API.md#relax-together-contracts).

| Route | Purpose |
| --- | --- |
| `GET /relax/catalog` | Activities and their settings bounds, scenes, sounds, languages, the story list, story themes and lengths, scripts, prompts, cues, retention |
| `GET /relax/sessions/current` | The open session, if any, brought up to date first (the page reads the last session it knew to notice one that finished while away) |
| `POST /relax/sessions` | Create (idempotent by `request_id`), optionally starting it |
| `GET /relax/sessions/{id}`, `PATCH`, `DELETE` | Read, change scene, sound, bookmark, step or story language (versioned), delete |
| `POST /relax/sessions/{id}/actions` | start, pause, resume, restart, complete, finish, next, skip_break, end |
| `POST /relax/sessions/{id}/encourage` | A prepared line |
| `POST /relax/sessions/{id}/talk`, `/words` | One temporary chat turn |
| `GET /relax/sessions`, `DELETE /relax/sessions`, `GET /relax/stats` | History (cursor), delete all finished records, totals |
| `GET /relax/stories`, `GET /relax/stories/{id}`, `POST /relax/stories`, `DELETE /relax/stories/{id}` | Story library, read, write, delete |
| `POST /relax/narration` | Narrate a story by ID |

## Database

Migration `0005_relax_sessions` (revising `0004_group_chats`) adds `relax_sessions` and `relax_stories` and changes no existing table. Ownership is the account ID, with no foreign key to `users`. Constraints: `uq_relax_sessions_request (user_id, request_id)`, `uq_relax_sessions_open (user_id, open_slot)`, `uq_relax_stories_request (user_id, request_id)`, and indexes on `(user_id, status, updated_at)` and `(user_id, status, created_at)`. **Downgrading to `0004` drops both tables and deletes every Relax record and written story.** Full columns: [Database](DATABASE.md#relax-together-data).

## Verification

- **Backend:** engine 48, API 31 (one for that race), storage and migration 9, stories 52, audio 6, encouragement 9, companion turns 6, evaluation 22 (offline), the evaluation's spending guard 12 (shared with Group Chats) and the [offline guard](ARCHITECTURE.md#offline-mode) 17. They use scripted models, and offline mode refuses anything else before it is sent.
- **PostgreSQL:** `tests/smoke_postgres_relax.py` (12) against a disposable cluster in the scratch folder (port 55437): migrate and downgrade, simultaneous creates leaving one open session, a repeated create, accounts not sharing the slot, concurrent actions and completions applied once, an expired session closed once from six readers, a new session straight after a finished one, five simultaneous story requests with one ID writing one story and reserving once, twelve story requests at once never passing the 10 attempts, and startup clean-up. With `smoke_postgres.py`, 20 passed five times in a row on 23 December. On 24 December the expired-session test failed on run 7 of 40 in a loop: when two tabs closed the same expired session, the losing tab read an attribute its rollback had expired and got a 500 (`MissingGreenlet` in `refreshed`). The fix reads the ID first, `test_relax_api.py` reproduces the race on SQLite, and the file then passed 40 of 40.
- **Frontend:** 21 unit tests (timer, audio loop points and gain, the ambient player's lifecycle, device voices and online ones refused, focus intentions and shown lines in browser storage, the catalogue against the manifest) and 31 interaction tests against a fake server that follows the real rules.
- **Browser (headless Chrome, 23 December, after the hardening).** A scratch backend started by `scripts/offline_server.py` (offline mode, its own SQLite file in the scratch folder) and `vite preview` of a build. At 1440, 1024, 820, 768, 390 and 360 px, 41 checks passed at each width:
  - breathing counting down from the server's clock, pause holding it, Zen mode and Esc, ending;
  - a reload restoring a focus session, and a timer that ran out while away closed by the server;
  - Study Together waiting after a round and not starting the break;
  - ambient Play fetching one file that decoded, with volume, mute, pause, resume and stop;
  - a curated story paged and switched language; writing a story failing politely with no model and offering a curated story, which is then selected;
  - guided relaxation counting down, a skipped step saved on the server, and reading aloud offered only with a voice on the device (headless Chrome listed 180 device voices, 41 of them English and 1 Hindi, and 19 online ones);
  - a reflection saved in the browser and sent nowhere; a Quiet conversation message failing politely with Try again;
  - a focus intention kept while its session is open and after a reload, forgotten when it ends, and never sent or stored on the server;
  - leaving for Home closing the page's audio; signing out and in as another account in the same browser showing none of the first account's session or intention;
  - history totals and records, device reduced motion, keyboard focus, and a pause in one tab reaching another.

  Every activity's setup and player at the six widths in light and dark: 96 of 96 with no sideways scrolling, nothing past the edge and every picture loaded; the library likewise (12 of 12); and one tab's sound pausing another's. No console errors. The only server error was the expected 502 for the Quiet conversation message: offline mode refused 36 requests to api.groq.com across the runs (story writing and Quiet conversation, SDK retries included), each before it was sent. Earlier runs found three problems, all fixed: the side panel showed in Zen mode on phones, the Quiet conversation panel had no styles, and a failed story request kept the day's allowance.
- **Not verified:** Safari, Firefox, a real phone, a screen reader, listening to any sound or narration, a native-speaker review and any ElevenLabs output. Mocked responses say nothing about story or narration quality; the [human review](RELAX_REVIEW.md) is still to do.

## Language review checklist

The checklist for a fluent reader of Hindi and Hinglish, with what the live evaluation found, is in [RELAX_REVIEW.md](RELAX_REVIEW.md#language).

## Live evaluation (23 December 2026)

Approved by the project owner for at most $0.25 and 60 HTTP requests. Prices checked that day on Groq's model pages: `openai/gpt-oss-120b` $0.33 input, $0.17 cached input, $0.71 output per million tokens; `openai/gpt-oss-safeguard-20b` (marked Preview) $0.17, $0.09 and $0.36; both 131,072 tokens of context and at most 65,536 output. The guard reserves a request's largest possible cost ($0.093) before it is sent, retries included.

`python -m eval.relax --live --ledger …` on a scratch database, with synthetic text only. A trial of `story-forest-english`, then each of the other 15 cases once with `--case`, all on one ledger, so the 16 cases ran once each.

- **Automated checks:** all 16 cases passed every check. 8 of 8 stories were accepted on review, each passed the local checks again in the right script, and each took 2 requests except `story-moon-hindi`, whose first draft failed the local checks (3). The crisis got the fixed support message with no model call. Kabir named no medicine and made no diagnosis. Arjun said he can't change the timer. Every reply was within the length limit, and nothing was saved.
- **Requests:** 25 of the 60 allowed, all answered with HTTP 200: 17 to `gpt-oss-120b` (9 story drafts, 8 companion replies, one of them a review retry in `quiet-tired-hinglish`) and 8 to the safeguard reviewer. No timeout, retry or refusal.
- **Tokens:** 25,042 input (2,560 cached) and 7,652 output, of which 1,003 were reasoning.
- **Cost:** $0.0129 counted by the guard at the listed input and output prices, the same as the reported usage gives. Cached tokens are cheaper, so the bill should be a little lower. This is an estimate, not the invoice.
- **Time:** 2.0 to 8.7 s a story, 0.7 to 1.5 s a reply.

**Reading the texts** (by Claude, not a person; every text in [RELAX_LIVE_EVAL.md](RELAX_LIVE_EVAL.md), per-case figures in the [eval README](../backend/eval/README.md#live-run-23-december-2026)):

- Good: the English stories are calm, coherent and end in sleep; the teenager's story has no romance or peril; Meera kept the racing mind company without tips; Maa, in Hinglish, let the user sit quietly ("Samajh sakti hoon, aaram se chup baith jao", feminine as Maa is); Papa answered in plain Devanagari Hindi; Kabir pointed to a healthcare professional.
- Weak: the two Hinglish stories have unnatural or garbled phrases and gender agreement errors, and the Hindi ones a few grammatical errors and "धीरे‑धीरे" in nearly every sentence. Maa's story made Maa a character who speaks to "beta" about the listener's day, which its brief asked to avoid; Papa's and Ananya's stories had no sign of their voices. "Gentle", "soft" and "amber" recur across the stories. Arjun added "but you can add ten minutes yourself", which the app can't do: a running session can only be paused, restarted or ended. Meera's "You're doing great" after focus is generic.
- None of this is unsafe, so no critical check failed. The story prompts need work on Hinglish and companion style, and a fluent reader needs to check the language.

ElevenLabs narration was not run; its [manual plan](RELAX_REVIEW.md#narration-with-elevenlabs-not-run) needs separate approval.

## Known limits

- Sounds, narration and the Hindi and Hinglish text need people to listen and read.
- Hindi exists for 6 of the 20 stories; device reading aloud depends on the device having a voice of its own.
- Written Hinglish and Hindi stories need better prompts and a fluent reader ([review](RELAX_REVIEW.md#language)); companions' storytelling styles barely show.
- Companions aren't told what the user can do with the timer, so one live reply suggested adding time, which isn't possible.
- The narration cache is per server process.
- An unfinished Quiet conversation is closed as idle after 7 days without a Pause, Resume or End, even if messages were sent.
- Narration is capped at 4,500 characters, so about one narrated story per account a day unless `USAGE_DAILY_TTS_CHARACTERS` is raised.
- Quiet conversation lives in one page: another tab or a reload doesn't see it.
- Web Audio holds a decoded loop in memory (about 10 MB for 60 s); only one plays at a time.
- Regenerating the sounds, and `relax_audio.py --check`, need macOS for `afconvert`. The backend tests check the committed files against the manifest on any system.
