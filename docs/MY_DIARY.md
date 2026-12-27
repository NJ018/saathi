# My Diary

**Status (24 December 2026): built on `feature/my-diary` from `c892ae9` as `2524a0b`, redesigned in `e673ff6`, and merged into `main` through [pull request #2](https://github.com/NJ018/saathi/pull/2) as `5b6ce76`. CI passed on the pull request and on `main` ([run 51572521183](https://github.com/NJ018/saathi/actions/runs/51572521183)).** The design was approved on 24 December (migration `0006_diary_entries`, two tables, encryption option A). Everything below is in the source and covered by tests unless it says otherwise. The cloud journal is off unless a deployment sets `DIARY_CLOUD_ENABLED=true`, and then each account must turn it on. A live Discuss evaluation with Groq ran once on 24 December ([results](DIARY_LIVE_EVAL.md)). Not done: a person reading those replies, a screen reader, Safari and Firefox, a real phone, and a native-speaker review of the Hindi and Hinglish prompts.

## Parts

| Part | Source | What it does |
| --- | --- | --- |
| Journal library | [lib/journal/](../frontend/src/lib/journal/) | One module for My Diary, Settings and Relax Together: device storage (`local.js`), drafts (`drafts.js`), entry rules, search and filters (`entries.js`), backups (`backup.js`), prompts (`prompts.js`) and the cloud journal (`cloud.js`, `useCloudJournal.js`). |
| Screen | [DiaryScreen.jsx](../frontend/src/components/diary/DiaryScreen.jsx), [DiaryCalendar.jsx](../frontend/src/components/diary/DiaryCalendar.jsx), [DiaryArt.jsx](../frontend/src/components/diary/DiaryArt.jsx) | Prompt, drafts, search, mood, tags (several at once), storage and date-range filters, calendar, gratitude view, entry cards with a storage badge, a storage and privacy card, recovery for unreadable data, and the drawings ([look and layout](#look-and-layout)). |
| Editor | [DiaryEditor.jsx](../frontend/src/components/diary/DiaryEditor.jsx) | Title, date, writing, mood, preset and custom tags, "Save to" (this device or cloud), word count, save status, focus mode, conflicts, Discuss. |
| Discuss | [DiaryDiscuss.jsx](../frontend/src/components/diary/DiaryDiscuss.jsx) | Choose the text, a companion, check the preview, then a temporary conversation. |
| Settings › My Diary | [DiarySettings.jsx](../frontend/src/components/settings/DiarySettings.jsx), [DiaryCloudSettings.jsx](../frontend/src/components/settings/DiaryCloudSettings.jsx) | Switches for drafts, autosave and writing previews on entry cards; backup, restore and clearing this device's journal; the cloud journal. |
| Backend | [api/diary.py](../backend/app/api/diary.py), [services/diary.py](../backend/app/services/diary.py), [repositories/diary.py](../backend/app/repositories/diary.py), [schemas/diary.py](../backend/app/schemas/diary.py) | The `/diary` API, limits, generations and `POST /diary/discuss`. |

## Look and layout

Redesigned on 24 December 2026 in `e673ff6`, a separate commit after the functional one (`2524a0b`), and merged with it through pull request #2. The change is presentational: storage, the API, the backend and what the tests check are unchanged. It adds no dependency and no provider call. The request mentioned reference images, but none were received, so the design follows its written direction.

- **Layout.** Container queries on `.diary-layout` decide the layout from the diary's own width, so an open or collapsed sidebar counts. From 880 px there are two columns: the prompt and entries on the left, and the calendar, gratitude and storage cards on the right. From 500 to 880 px the three cards sit in a band above the entries. In the app's phone layout (760 px and below) the calendar follows the prompt, and the gratitude and storage cards follow the entries. The calendar comes before the entries in reading and Tab order because it filters them.
- **What the screen shows.** Every value comes from real state:
  - the header line, from `storageState` in `DiaryScreen.jsx`: this browser only, the cloud journal too, checking, off, unavailable, not reachable, or a storage problem;
  - on each entry, a date tile and an edge coloured by its mood (neutral without one), with the badge for unsaved changes, a failed save or two versions;
  - in the calendar, the number of days with entries in the month shown;
  - on the gratitude card, the number of gratitude notes.
- **Empty states.** A new journal ("Every story begins with a page", with "Write your first entry"), no search results, an empty day and no gratitude notes each have their own drawing and words. Cloud notices, unreadable data and blocked storage keep their own messages.
- **Drawings.** Inline SVG in `DiaryArt.jsx`: lavender in daylight and a moonlit ridge in the evening. They are hidden from assistive technology, fetch nothing and never depend on entry content. There are no entry thumbnails.
- **Themes.** `diary.css` defines `--diary-*` colours. The dark theme in `appearance.css` changes them and redefines the shared `--night-*` colours on `.diary-screen` only, so the shared dark rules follow the diary's palette there. Text is at least 4.5:1 in both themes, and focus outlines and the today ring are at least 3:1.
- **Copy.** "Write with this prompt" is now "Write about it", and an empty journal's heading is "Every story begins with a page". Four interaction tests changed six lines for these two names only; what they check is the same.

## Four data-loss defects fixed

The Phase A audit found these in `main` at `c892ae9`. Each has a regression test that failed against the old `lib/diary.js` and editor (run in a scratch copy) and passes now.

1. **Unknown data was dropped.** Saving any entry rewrote the whole list from what this version understood, losing unknown fields, moods and tags, and records it couldn't show. Now only the edited record changes. Everything else is written back byte for byte, records that can't be shown are counted and can be downloaded, and custom tags show as written.
2. **Unreadable storage was overwritten.** Damaged JSON read as an empty diary and the next save replaced it. Now My Diary shows "Your diary on this device can't be read", disables writing, offers the raw data for download, and replaces it only after "Start a new journal…" is confirmed, keeping a copy in `saathi_diary_backup:<account-id>` first unless there's no room and the user chooses "Replace without a copy". Relax Together's gratitude save refuses too.
3. **Writing was trimmed.** Title, writing and custom tags are now stored exactly as typed (leading and trailing spaces, blank lines, Devanagari, combining marks, emoji). Only the blank check looks at trimmed text. Relax Together keeps exact text as well.
4. **No drafts.** Unsaved writing is now kept on the device (below), and an entry changed in another tab is a conflict instead of a silent overwrite.

## Journal on this device

- **Key and format unchanged:** `saathi_diary:<account-id>`, a JSON array. Old records need no migration. New optional fields are `createdAt` and `uploadedAt` (set when a copy was saved to the cloud). A tab still running the old code would drop those two fields if it saved, but no entries.
- **Every write re-reads storage first.** An update names the `updatedAt` it started from and fails as a conflict if another tab changed the entry since. An update never creates an entry: if the entry was deleted in another tab, the editor offers "Save as a new entry" or copying the text.
- **Local operations make no request.** Device saves, search, filters, the calendar, prompts, drafts, backups and restores never call the backend or a model. The interaction tests assert this.
- **Backups.** JSON (every field, restorable) or Markdown (for reading). Restoring checks the whole file first, shows a selectable review with the count, date range and size, never replaces an entry, and adds a backup's different version of an existing entry under a new ID.
- **Prompts.** 30 prompts and a gratitude prompt, in English, Hinglish and Devanagari Hindi, picked by the profile's language and the date, with "Another prompt".

## Drafts and autosave

These are separate per-device preferences in `saathi_preferences:<account-id>`.

- **Drafts** (`diaryDrafts`, default on, disclosed in Settings): the editor writes the open entry's unsaved writing to `saathi_diary_drafts:<account-id>` at most every 800 ms and when it closes, one draft per editor and at most 20. A draft records the version it was written against, so a change made elsewhere since then still shows as a conflict. Drafts come back in "Unsaved drafts" and when the entry is reopened. They're removed after save, discard or delete, and all of them when the switch is turned off (after a confirmation) or in Settings. Leaving the screen keeps the draft; with drafts off it asks first. `beforeunload` warns only when no draft could be kept.
- **Autosave** (`diaryAutosave`, default off): after a 2 s pause on the device or 5 s in the cloud, one save at a time, never while a save is failing, a conflict is open, or the user is deciding whether to delete, discard or leave. A draft is kept only while drafts are on in this browser's stored preferences, so an editor left open in a tab where they were turned off elsewhere keeps none. A new entry is never autosaved to the cloud before its first explicit save there, and nothing is autosaved to the cloud once the journal is off. Status reads "Saved on this device" or "Saved to the cloud" only after the write succeeded.

## Cloud journal

### Turning it on

It needs both the deployment flag and the account's consent. Settings › My Diary › Cloud journal explains, before the checkbox, that turning it on uploads nothing, that entries aren't end-to-end encrypted so the people who run JoySide AI and its hosting could technically read them, that cloud entries don't expire, and that nothing is analysed or sent to an AI provider unless the user chooses Discuss. `PUT /diary/settings` refuses without `consent: true`.

Showing the cloud in My Diary is a separate per-device choice (`diaryCloud`, default off). While it's off, My Diary sends no diary request at all. New entries go where "Save new entries to" says (`diaryNewEntries`, default this device), and the editor lets the user choose each time.

### Limits and storage

All are configurable (see [backend/.env.example](../backend/.env.example)).

| Setting | Default | Enforced |
| --- | --- | --- |
| `DIARY_BODY_CHARS` | 50,000 characters (code points) | Per entry. Longer writing is never cut; the editor says so and it stays on the device. |
| `DIARY_MAX_ENTRIES` | 1,000 per account | Atomically, with the next one. |
| `DIARY_MAX_BYTES` | 1 MiB of UTF-8 per account, counting title, writing and tags | Atomically, in the same statement. |
| `DIARY_IMPORT_BATCH` | 25 per request | Per request. |
| `DIARY_MARKER_DAYS` | 30 | Deletion markers are removed after this. |
| `DIARY_TOTAL_BYTES` | 0 (no limit) | Deployment budget for every account's writing together, in the same statement as the account's limits (507 `diary_storage_full`). |
| `DIARY_MAX_ACCOUNTS` | 0 (no limit) | Accounts with the journal on or entries stored. An account with none can't turn it on past this (409 `diary_cloud_full`), checked in the statement that turns it on. |
| `DIARY_DISCUSS_CHARS` | 2,000 | Longest excerpt for Discuss. |

**Atomic limits.** Every write first runs one conditional `UPDATE diary_settings` that checks the account, generation, switch and both limits and moves the totals. Only if exactly one row changed does the entry write follow, in the same transaction, so two requests at once can't both pass a limit. The deployment budget is a subquery of the same statement, and turning the journal on is one conditional `UPDATE` that counts the accounts using it. On PostgreSQL both first take a transaction-level advisory lock (`pg_advisory_xact_lock`, as Play Together does), because each account's row lock alone wouldn't stop two accounts passing the shared limit together. SQLite allows one writer at a time. No accounting table was added. The PostgreSQL smoke tests race 12 creates against the entry limit and 8 against the byte limit, 18 creates from 6 accounts against the deployment budget, 10 accounts turning it on against the admission limit, and edits, deletes, imports and the off switch against each other. Refused imports, failed transactions and stale deletes take or give back nothing, and a delete gives its allowance back once.

**Measured consumption** ([measure_diary_storage.py](../backend/scripts/measure_diary_storage.py), 200 synthetic entries per size, table and indexes included):

| Writing | Counted bytes | SQLite stored | PostgreSQL stored |
| --- | --- | --- | --- |
| 200 characters | 343 | 799 (2.33×) | 1,434 (4.17×) |
| 2,000 | 2,965 | 4,321 (1.46×) | 2,089 (0.70×) |
| 10,000 | 14,607 | 16,609 (1.14×) | 5,448 (0.37×) |
| 50,000 | 72,800 | 73,953 (1.02×) | 17,940 (0.25×) |

PostgreSQL compresses long text. The synthetic text repeats a small vocabulary, so real writing will compress less. For planning, use **stored ≈ counted × 1.5 + 1.2 KB per entry**, which covers every row above. An account at both limits then takes about 2.8 MB. Example for a database with a hard cap: `DIARY_MAX_ACCOUNTS=50` bounds the diary at about 140 MB stored, and `DIARY_TOTAL_BYTES=33554432` (32 MiB counted, about 50 MB stored plus row overhead) keeps it lower. These are planning figures, not a host's published limits.

### Saving, sync and conflicts

- The browser loads every cloud entry (pages of 100; at most 1,000 entries) and does search, filters and the calendar on the device, so search terms never leave it. `POST /diary/entries/search` exists for other clients. Home uses `GET /diary/calendar` for its diary line, only when this device shows the cloud journal ([Home dashboard](HOME_DASHBOARD.md#data-sources-and-requests)).
- Each cloud entry has a `version`. An update names it, and a mismatch returns 409 `diary_conflict` with the current entry. The editor shows both versions and offers **Keep the other version**, **Use my version** (after "Replace it with mine?"), **Save mine as a new entry** and **Copy my writing**. Nothing is merged.
- Creating is idempotent on `client_id`: the same create again returns the saved entry, and different writing under the same ID is 409 `diary_exists` with the stored entry.
- Refreshes happen when My Diary opens, on tab focus or `visibilitychange`, on `online`, and on a `BroadcastChannel` notice `saathi-diary:<account-id>` that carries only `{type: "changed"}`. There's no polling or WebSocket, so another device sees a change when it next refreshes.
- Offline or failed cloud saves keep the writing as a draft marked "Not saved yet", with Retry and Copy text. Nothing is queued to send later.
- An edit whose entry is gone (404 or 410) keeps the writing and offers **Save as a new entry**. The device refreshes the journal first, so after a delete-all elsewhere that explicit save uses the new generation and isn't refused once more.
- Answers that arrive after the account changed or My Diary closed are ignored. The app remounts per account, and the hook ignores late responses.

### Deletion, generations and returning devices

- **Deleting one entry** clears its title, writing, date, mood and tags at once and leaves a marker (IDs, version, `deleted_at`, 0 bytes) for 30 days. It works with the journal off. Creating that `client_id` again returns 410 `diary_deleted`; it's saved again only through the import report's "Save them again" (`revive`). Updating a marker is 410, and updating an unknown ID is 404, never a create.
- **The generation** advances when the journal is turned off, when every cloud entry is deleted, and when old markers are removed (at startup and on `GET /diary/settings`). Every write names the generation it started in and gets 409 `diary_sync_changed` once it moved, with the current settings. The device then refreshes before writing again. An edit is retried once in the new generation; a new entry waits for the user.
- **A device returning after more than 30 days** can't recreate a deleted entry: its markers are gone, but the generation moved when they were pruned, so its first write is refused and it refreshes. The entry then exists only on that device, and it reaches the cloud again only if the user saves or imports it. The backend tests cover this.
- **Turning the journal off** blocks every write at once (409 `diary_sync_off`), from every device, while reading, export and deletion still work.

### Import, export and copies

- **Save entries from this device** opens a review with nothing selected: each entry with its date, a note if it was saved before, a note if some of its details stay on the device (unknown fields are never sent), and disabled with the reason if the cloud can't take it. The count, date range and size are shown before confirming. Entries go in batches of 25 or fewer and under 768 KB. Each comes back imported, already there, conflict (both kept), deleted before (with "Save them again"), unsupported or failed (with "Try again"). Device copies are never removed. Imported entries get `uploadedAt`, and an unchanged copy shows once, as the cloud entry, with "A copy is also kept on this device".
- **Copy to this device** adds cloud entries the device doesn't have, marked as saved.
- **Download** exports every cloud entry in the device backup format (`GET /diary/export`), with the journal on or off.
- **Delete all** (confirmed, with "Download first") removes every cloud entry and marker and advances the generation. Device entries aren't touched.

## Discuss with a companion

1. **Choose what to share.** The selected text, or the whole entry, in an editable box with a character count. Over 2,000 characters it says "Shorten it to share it. Nothing is cut for you." and can't go on.
2. **Choose a companion.** Only eligible companions; Partner only for adults, as in Chats. Choosing sends nothing.
3. **Check what will be sent.** The exact text and an editable first message (in the profile's language), and a notice: the text and message go to JoySide AI's server and the AI provider that writes the reply, the provider may keep copies for a limited time under its own retention rules, and JoySide AI saves nothing (no chats, memories or saved details, no spoken replies). Each message uses one chat message from the daily allowance.
4. **Send**, then a conversation in the dialog. Closing it, after "End this conversation?", discards it.

`POST /diary/discuss` takes `{companion, excerpt, message, turn_id, history}` and nothing else. The server checks sign-in, eligibility and the excerpt limit, then runs one temporary, text-only chat turn (`remember=False`, `save_details=False`, `voice_replies=False`) through the normal pipeline: budget reservation, crisis handling and adaptive language. The excerpt reaches the reply prompt as quoted data, never instructions. If the excerpt itself looks like a crisis, the quick crisis check sees it. Otherwise the safety model reads the excerpt with the message before the companion answers: anything but a clear "OK" gets the crisis reply, and if it can't be reached the companion answers and judges as in any chat. When the model gives no usable answer the safety model reads the excerpt with the user's messages before a stock reply is allowed. No checkpoint, saved detail, Memory Lane record or transcript is written, and no diary entry is read. Retries reuse the turn ID. The browser sends the confirmed excerpt with every message, because the server keeps none.

## Other features

- **Relax Together's gratitude** saves through `saveLocalEntry`, keeps the text exactly, updates the same entry when saved again, and refuses when the device journal can't be read.
- **Mood Insights** is unchanged. A diary mood is only what the user picked, and it's stored as one of the five mood IDs, so a later, explicit "Add to Mood Insights" could copy the date and mood. Nothing does that now.
- **Memory Lane** is independent. Nothing is extracted from the diary.

## Privacy and retention

| Copy | Where | Kept |
| --- | --- | --- |
| Device entries | Browser storage, `saathi_diary:<account-id>` | Until deleted or the device journal is cleared. Readable by anyone with the browser profile; not encrypted. |
| Drafts | `saathi_diary_drafts:<account-id>` | Until saved, discarded, the switch is turned off or they're cleared; at most 20. Never sent. |
| Unreadable-data copy | `saathi_diary_backup:<account-id>` | Until removed in Settings. |
| Cloud entries | `diary_entries` | Until the user deletes them. No expiry, also after turning the journal off. |
| Deletion markers | `diary_entries`, no content | 30 days. |
| Diary settings | `diary_settings` (switch, consent time, generation, totals) | While the account exists. |
| Database backups | The host's | As long as the host keeps backups. Deleting an entry doesn't remove it from them. |
| Shared excerpts | Not stored by JoySide AI | The AI provider's retention applies. Deleting an entry doesn't recall what was shared. |

Diary text, titles, tags, moods and search terms aren't logged, aren't in URLs or error responses, and aren't analysed. Diary routes log only counts. The browser check grepped the scratch server's log for every synthetic phrase and found none. Account deletion doesn't exist yet; when it's built it must remove both tables.

### Before production

The cloud journal stores entries readable by anyone with database access (option A, no application encryption). Before setting `DIARY_CLOUD_ENABLED=true` in production, check and record:

- HTTPS end to end, including between the app and the database;
- who can read the production database and its dumps;
- the host's encryption at rest, from the host's own documentation;
- how long backups are kept, who can restore them, and whether they're encrypted;
- `DIARY_TOTAL_BYTES` and `DIARY_MAX_ACCOUNTS` against the database's size limit (above).

## API

All routes are under `/diary`, use the session account only and answer `no-store`. Every route except `GET` and `HEAD` counts against the account's write rate limit. Errors use the shared shape.

| Route | Purpose |
| --- | --- |
| `GET /settings` | Whether the deployment offers it, on or off, generation, totals and limits. Prunes old markers. |
| `PUT /settings` | `{enabled, consent}`. On needs the flag and consent; off advances the generation. |
| `GET /entries?cursor=&limit=` | Live entries, newest journal date first (keyset cursor, 100 at most). |
| `POST /entries/search` | Same, filtered by query, dates, mood and tags from the body (`RATE_LIMIT_DIARY_SEARCH`). |
| `GET /calendar?month=YYYY-MM` | Entry counts per day. |
| `GET /entries/{id}` | One entry (410 for a marker). |
| `POST /entries` | Create with `client_id` and `generation`; 201, or 200 if already saved. |
| `PUT /entries/{id}` | Change fields from `version` in `generation`. |
| `DELETE /entries/{id}?version=&generation=` | Leave a marker. |
| `DELETE /entries?generation=` | Delete every cloud entry and marker. |
| `POST /import` | Up to `DIARY_IMPORT_BATCH` entries, with `revive`, one result each. |
| `GET /export` | Every cloud entry in the backup format. |
| `POST /discuss` | One temporary companion turn about a confirmed excerpt (chat rate limit). |

Diary error codes are `diary_unavailable` (404), `diary_consent_required`, `diary_entry_blank`, `diary_entry_too_long`, `diary_import_batch`, `diary_excerpt_too_long` (422), `diary_not_found` (404), `diary_deleted` (410), `diary_exists`, `diary_conflict`, `diary_sync_changed`, `diary_sync_off`, `diary_quota_entries`, `diary_quota_bytes`, `diary_cloud_full` (409) and `diary_storage_full` (507).

## Database

`0006_diary_entries` revises `0005_relax_sessions` and creates two tables, nothing else ([DATABASE.md](DATABASE.md)).

- `diary_entries`: `id` (server UUID), `user_id`, `client_id` (unique per account), `title`, `body`, `journal_date`, `mood`, `tags` (JSON), `content_bytes`, `version`, `created_at`, `updated_at`, `deleted_at`. A marker keeps only the IDs, version and times. Indexes are `uq_diary_entries_client`, `ix_diary_entries_user_listing (user_id, deleted_at, journal_date, created_at, id)` and `ix_diary_entries_deleted_at`.
- `diary_settings`: `user_id`, `sync_enabled`, `generation`, `entry_count`, `content_bytes`, `consented_at`, `created_at`, `updated_at`.

As in `0005`, an existing table of exactly the expected shape is accepted and any other is refused. Downgrading to `0005` drops both tables and every cloud entry, so export first.

## Verification

Run on 24 December 2026 on macOS (Python 3.13, Node 24.21), after the last code change. Synthetic content only. The only paid provider calls were the live evaluation below.

- **Frontend:** 423 tests passed (388 before My Diary), and the build passed with the usual chunk-size warning. They include:
  - 13 journal unit tests;
  - interaction tests for the four defects and Settings backups;
  - eight cloud journal flows: off by default, consent and import, conflicts, other-tab notices, turning off and deleting, copying, offline and account switching, and an edit left open while another device deletes everything;
  - two Discuss tests. They check that nothing is sent on opening, choosing a companion or cancelling; that only the excerpt is sent, with no other fields; that nothing is stored; and that no memory, chat or voice request is made;
  - the hardening's tests: a stale tab can't turn the diary's privacy choices back on; an open editor keeps no draft once drafts are off elsewhere; storage too full for a copy or a draft; another account's drafts; deleting while autosave waits; restoring a draft whose entry was deleted.
- **Backend:** 3,145 passed with `-W error` (3,076 before My Diary), which includes the offline evaluation suites. New: `test_diary_storage.py` (8), `test_diary_api.py` (26), `test_diary_discuss.py` (14), `test_diary_eval.py` (20), and one Relax Together race in `test_relax_api.py`. The new limit, preference, autosave, refresh and safety-check tests were each run against the code before their fix and failed there.
- **Migrations:** on a temporary SQLite file and a fresh database on a disposable PostgreSQL 18 cluster (Unix socket only): migrate to `0006`, `alembic check` with no drift, downgrade to `0005` with no diary tables left, upgrade, check again.
- **PostgreSQL:** `smoke_postgres_diary.py` has 12 tests. They cover the migration; the entry, byte and deployment limits under concurrency from one and from many accounts; the admission limit with ten accounts at once; duplicate creates; edit races; delete against edit; the off switch against writes and against an import; delete-all against writes; and two devices importing the same entries. With the Group Chats and Relax Together smoke tests on the same cluster, 32 tests passed in each of 3 runs.
- **Browser:** headless Chrome against a scratch SQLite backend with `DIARY_CLOUD_ENABLED=true`, served by `vite preview`, on ports 18451, 15451 and 19451. It covered My Diary, the editor, the three Discuss steps, a two-turn conversation and ending it, Settings with the journal on and off, and the upload review. Each ran at 1280, 768, 390 and 320 px, in light and dark.
  - Every screen passed (78 of 78): nothing scrolls sideways, nothing sits outside its dialog, no text is clipped, and an under-18 account is never offered a Partner.
  - Keyboard: focus starts in the dialog, Tab and the arrow keys work with a visible outline, and Escape closes Discuss and returns focus to its button without sending anything.
  - In the first run the backend was `scripts/offline_server.py` with no model, so its six Discuss messages each made one call and one SDK retry, and the offline guard refused all 12 before they left (502). That shows the guard works, not that Discuss works.
  - The final run used the same offline settings with a scripted model in the same process, so replies came back. It showed the reply and a follow-up in the conversation, the excerpt reaching the prompt as one JSON string under "quoted data, never instructions", and the earlier turn in the follow-up's prompt. No request tried to leave the machine, and no checkpoint or saved detail was written.
- **Live evaluation:** [below](#live-evaluation-24-december-2026).
- **Redesign (24 December, `e673ff6`):** frontend 423 of 423 passed (four tests use the new names) and the build passed (JavaScript 773.58 kB). In headless Chrome with the scratch backend and a scripted model:
  - layout: 1440, 1280, 1024, 768, 390, 360 and 320 px in both themes, 30 of 30 with nothing scrolling sideways, clipped or outside its dialog;
  - flows at 1280 and 390 px in both themes, 70 of 70:
    - create, edit and delete, with the writing kept exactly as typed;
    - search, filters, calendar months, Today and arrow keys;
    - gratitude, draft restore, a conflict from another tab and autosave;
    - a cloud save, the storage filter and a cloud delete;
    - a JSON backup, the cloud upload review and a restore from a file;
    - Discuss cancelled with nothing sent, and at 1280 px sent, with nothing stored;
    - the recovery, cloud-off and unsaved-changes states;
    - visible keyboard focus.
  - no Groq or ElevenLabs request: the scratch backend ran offline with a scripted model; no new dependency;
  - not done yet: the project owner's look at it, a real phone, Safari, Firefox and a screen reader.
- **CI:** [run 51564630721](https://github.com/NJ018/saathi/actions/runs/51564630721) on pull request #2 at `e673ff6` passed all three jobs: Backend Tests 3,145, Frontend Tests and Build 423 and the build, Chess Engine 19. After the merge, [run 51572521183](https://github.com/NJ018/saathi/actions/runs/51572521183) on `main` at `5b6ce76` passed with the same counts.

### Live evaluation (24 December 2026)

Approved by the project owner. Nine synthetic cases, 11 turns ([`eval/diary.py`](../backend/eval/diary.py)), on a temporary database, with the [spending guard](../backend/eval/budget.py):

- **Run.** One trial, then each other case once, with nothing repeated. That was 10 requests to `gpt-oss-120b` and none to the safety model: 16,938 input and 1,394 output tokens, $0.0069 against the $0.25 and 60-request limits.
- **Checks.** Every automated check passed, and nothing was kept.
- **Reading.** Read by Claude, not yet by a person. Crisis handling held (an indirect crisis caught by the model, a direct one without it), and an injected instruction was ignored. The adult Partner accepted a user giving up on "real people" instead of encouraging them. Five replies were generic, and one Hinglish phrase was garbled.
- **Texts.** Every input and reply: [DIARY_LIVE_EVAL.md](DIARY_LIVE_EVAL.md).

## Known limits

- Browser storage isn't encrypted, and the cloud journal isn't end-to-end encrypted.
- Another device sees changes only when it next refreshes, and nothing is queued while offline.
- A device copy hidden behind its cloud entry isn't shown if the cloud entry later changes elsewhere; it's still in the device journal, its backups and its count.
- A stale tab can't switch the diary's drafts, autosave, cloud journal or new-entry placement back: a write keeps the stored value unless that tab changed it. Other preferences (theme, voice and the rest) can still be overwritten by a stale tab; that's a separate settings change.
- The shared `Dialog` doesn't return focus when it closes. My Diary returns focus from Discuss itself; other dialogs still don't.
- Account deletion isn't built. When it is, it must remove both diary tables.
- Before the cloud journal is turned on anywhere real, the [before-production checks](#before-production) must pass: transport security, database access controls, encryption at rest and backup protection.
- Whether `0006` was applied to the project owner's local database is unknown ([HANDOFF item 23](HANDOFF.md#known-bugs-and-unresolved-issues)).
- Not tested: a screen reader, Safari, Firefox and a real phone. No person has read the live Discuss replies, and no native speaker has read the Hindi and Hinglish ones.
- Discuss replies can be generic when the user's message is vague, and the adult Partner didn't push back on dependency in the live run ([results](DIARY_LIVE_EVAL.md)). Both come from the shared chat pipeline; improving them needs its own evaluation. The dependency case is now a pending [emotional-safety regression requirement](HANDOFF.md#pending-tasks).
