# Settings, privacy and account management

**Status (26 Dec 2026): approved items built, account deletion and deleting the server's conversation context included ([account deletion](#account-deletion)), and merged into `main` as `3e019de` through [pull request #9](https://github.com/NJ018/saathi/pull/9); deletion stays a release blocker until verified on production-like infrastructure.** Built on `feature/settings-privacy-claude` in `../saathi-settings-claude`, from `origin/main` at `f976fd9`; the branch and worktree were deleted after the merge. [As built](#as-built-26-december-2026) says what works and how it was checked, and [deployment readiness](#deployment-readiness) lists what a launch still needs. The audit and proposals below are kept as they were approved; where the built version differs, the as-built section wins.

Evidence levels used below: **source** (read in the code at `f976fd9`), **tested** (an existing automated test covers it), **provider docs** (read in the provider's official documentation or server source on 26 December 2026), **proposal** (not built).

## Starting point

| Check | Result at `f976fd9` |
| --- | --- |
| Backend `python -m pytest -p no:cacheprovider -q -W error` (offline, shipped defaults) | 3,630 passed |
| Frontend `npm test` | 530 passed |
| Production build | Passed; JS 987.90 kB (280.39 kB gzipped), over the 500 kB warning as before |
| Offline evaluations, Chess Engine, PostgreSQL smoke | Not re-run in Phase A (no code changed). Last recorded: 383, 19 (CI), 52. They run again in Phase H. |

The backend ran in an ephemeral `uv` overlay (`uv run --no-project --python <the checkout's backend/.venv python> --with pytest --with 'pillow>=12'`), which adds pytest and Pillow without changing the shared virtual environment. The frontend has its own `npm ci` install in the worktree, not a link to the original checkout's `node_modules`. Another worktree, `../saathi-settings` on `feature/settings-privacy`, already existed with an untracked `docs/SETTINGS_PRIVACY.md`; it was not read, used or changed. It was deleted with its branch on the owner's request on 27 December, after that file (a separate Phase A audit, never committed) was copied outside the repository, to `~/saathi-backups/2026-12-27-saathi-settings/`.

## What Settings does today

Settings is one route with eleven sections chosen by `?section=` (`profile` is the default and has no parameter). Source: [SettingsScreen.jsx](../frontend/src/components/settings/SettingsScreen.jsx), [SettingsPanels.jsx](../frontend/src/components/settings/SettingsPanels.jsx), [Profile.jsx](../frontend/src/components/Profile.jsx).

| Section (`?section=`) | Exists today | State |
| --- | --- | --- |
| Profile and language (default) | Name, age, gender, conversation language, Hindi/Hinglish form of address; `PUT /profile` full upsert, validated server-side | Works. Last write wins, so an old tab's form can overwrite a newer save. Settings is English-only; "conversation language" changes companions' language, not the screens. |
| Companions (`companions`) | Companion list opening chats; up to 9 favourites (browser, per account); Partner choice for adults; unavailable favourites listed with Remove | Works. Partner eligibility is enforced on the server for chat, voice, games, saved details and groups ([eligibility.py](../backend/app/services/eligibility.py)); deleting stays open to the owner. |
| Voice (`voice`) | Spoken-replies toggle only when some companion can speak (hidden while `TTS_ENABLED` is off, the default); playback speed; Voice Lounge link only when `VITE_VOICE_LOUNGE_ENABLED` is on | Works and is accurate with speech off. |
| Appearance (`appearance`) | Light, dark, system theme, per browser | Works. Theme changes don't reach other open tabs, and an old tab can write its theme back. |
| History and memory (`history`) | "Remember our conversations" (browser); clear saved chats in this browser, optionally with scrapbook moments kept from them; "Save a few details across chats" (browser); Manage Memory dialog; Memory Lane link; unreadable scrapbook copy download/remove | Works, with the stale-tab and wording defects below. No per-conversation delete, no server conversation deletion. |
| My Diary (`diary`) | Drafts, autosave, previews, device journal backup/restore/clear, optional cloud journal (consent, upload review, copy here, delete all, turn off), unreadable-copy handling | Works (My Diary's own tests). Not rebuilt here. |
| Mood Insights (`mood-insights`) | Device check-ins download/clear, optional cloud mood history (consent, upload, delete all, turn off), unreadable-copy handling | Works (Mood Insights' own tests). Not rebuilt here. |
| Notifications (`notifications`) | Two rows labelled "Planned" | Nothing works. One planned row ("Companion updates") conflicts with the no-pressure rule and should go. |
| Privacy and data (`privacy`) | Home's two choices (conversation previews on, Memory Lane details off by default); links to History, My Diary settings, Memory Lane; "Download account data" and "Delete your account" labelled "Planned" | Home choices work. The rest is links and placeholders. |
| Account (`account`) | Sign-in email shown; "Change sign-in email" labelled "Planned"; Sign out (revokes this session on the server) | Sign out works and keeps local data. |
| About and support (`about`) | Three help answers | Accurate but thin. There is no support contact or feedback channel anywhere in the app or docs. |

## Defects and privacy weaknesses

Each was found in source at `f976fd9`. None is fixed yet.

| # | Finding | Where | Effect |
| --- | --- | --- | --- |
| F1 | `remember` and `saveDetails` aren't in `PRIVACY_KEYS`. Every tab writes all preferences back whole, so an older tab switches "Remember our conversations" and "Save a few details" back on after another tab turned them off, and keeps sending `remember: true` / `save_details: true`. | [state.js](../frontend/src/lib/state.js), [App.jsx](../frontend/src/App.jsx) | Consent withdrawal undone by a stale tab. The account-wide pause on the server still stops saved details; nothing stops checkpointing. |
| F2 | `diaryPreviews` isn't in `PRIVACY_KEYS` either, nor are `theme`, `partner`, `voiceReplies`, `speed`, `gameSpeed`, `relaxReduceMotion`, `loungeVoice`. | same | A stale tab turns diary previews back on and reverts other choices. |
| F3 | Saved chats don't follow other tabs. Each tab writes its whole in-memory chat list on every change. | [App.jsx](../frontend/src/App.jsx) | Clearing chats in one tab is undone by the next message in an older tab; two tabs chatting at once lose each other's messages. |
| F4 | No server conversation deletion exists. Clearing chats removes the browser copy only; LangGraph checkpoints stay. | [chat.py](../backend/app/api/chat.py), [turns.py](../backend/app/services/turns.py) | The user can't remove what the server keeps of their conversations. |
| F5 | Checkpoints are kept forever, and every turn's superseded checkpoints stay too. `finalize` trims the live state to 12 messages, but older checkpoints still hold everything said before. | [respond.py](../backend/app/graph/nodes/respond.py) | Full transcripts accumulate on the server with no retention. |
| F6 | `usage_events` (one row per chat and group message: companion, message length, crisis flag, time) is written but never read and never pruned. | [chat.py](../backend/app/api/chat.py), [group_chat.py](../backend/app/services/group_chat.py) | A permanent per-account record that includes crisis flags. |
| F7 | The clear-chats dialog says "Server records follow their existing retention settings". Checkpoints have none. | [SettingsPanels.jsx](../frontend/src/components/settings/SettingsPanels.jsx) | Inaccurate privacy copy. |
| F8 | Privacy panel says diary "Entries are kept in this browser", which is wrong when the cloud journal is on, and doesn't mention mood check-ins. | same | Inaccurate privacy copy. |
| F9 | No account-wide export or deletion. Deleting the `users` row alone would leave sessions, games, groups, Relax, diary, moods, saved details, usage rows and checkpoints. | whole backend | Release blocker already listed in [project status](PROJECT_STATUS.md). |
| F10 | `auth_sessions` has no creation time, last use or index on `user_id`. Sessions can't be listed or told apart, and "sign out everywhere" isn't possible. | [models.py](../backend/app/db/models.py) | No session management. |
| F11 | Every sign-in's Supabase verification issues a Supabase session (access and refresh token) that JoySide AI discards unused and never revokes. | [auth.py](../backend/app/api/auth.py) | Unused provider refresh tokens accumulate. They never leave the backend's memory, so the risk is low. |
| F12 | On SQLite, `PRAGMA foreign_keys` is never turned on, so `ON DELETE CASCADE` on the group tables doesn't fire. Game child tables have no foreign keys at all. | [session.py](../backend/app/db/session.py), [models.py](../backend/app/db/models.py) | Any bulk deletion must delete child rows explicitly, as the existing repositories already do. |
| F13 | Notification placeholders include "Companion updates", an engagement-style notification. | [SettingsPanels.jsx](../frontend/src/components/settings/SettingsPanels.jsx) | Contradicts the no-pressure rule. |

Already sound and kept: session tokens are 256-bit random values stored only as SHA-256 hashes; cookies are HttpOnly, `SameSite=Lax`, `__Host-` and Secure in production; every write checks Origin; sign-in always issues a new token and deletes the previous one (no session fixation); logout deletes the session row; private queries are account-scoped; saved details have an account-wide pause and a generation fence that stops a running turn from saving after the user changed something ([MEMORY_LANE.md](MEMORY_LANE.md)); logs carry only a 12-character hash of the account ID.

## Preference ownership

"Device" means this browser profile for this account (`saathi_preferences:<account-id>` unless stated). "Stale-tab safe" means another tab's older copy can't write it back.

| Preference | Storage | Default | Scope | Across devices | Validation | When changed | Stale-tab safe today | Proposed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Preferred name, age, gender, language, Hindi address | `users` row | none (onboarding) | Account | Yes | Server: name 1–50 chars, no control chars; age 1–130 integer; enums | Next turn, Home greeting, eligibility, labels | Last write wins | Add an optional "expected" copy so a stale form gets 409 (no migration) |
| Saved-details pause | `memory_settings.paused` | off | Account | Yes | boolean | Stops capture and use on every device at once | Yes (generation fence) | Keep |
| Cloud journal / cloud mood consent | `diary_settings`, `mood_settings` | off | Account | Yes | deployment flag + consent | Fences writes by generation | Yes | Keep |
| Remember our conversations | device | on | Device | No | `!== false` | Switches between saved and temporary chat space | **No (F1)** | Write only when changed here; follow other tabs |
| Save a few details | device | off, and off whenever remember is off | Device | No | needs remember | Sends `save_details` | **No (F1)** | same |
| Spoken replies | device | on (hidden while speech is off) | Device | No | boolean | Sends `voice_replies` | No (F2) | same |
| Playback speed | device | "1" | Device | No | 0.85, 1, 1.15 | Audio playback | No | same |
| Theme | device | light | Device | No | light, dark, system | `data-theme` on `<html>` | No; other tabs don't update | same, and follow other tabs |
| Partner choice | device | most recent Partner chat, else suggestion | Device | No | string; server checks eligibility | Which Partner shows | No | same |
| Game speed, Lounge voice, Relax reduce motion | device | normal, companion, off | Device | No | enums | Pacing, lounge, Relax | No | same |
| Diary drafts, autosave, cloud shown here, new-entry default | device | on, off, off, device | Device | No | enums | My Diary | Yes (`PRIVACY_KEYS`) | Keep |
| Diary previews | device | on | Device | No | boolean | Entry list text | **No (F2)** | same |
| Mood cloud shown here, new check-in default | device | off, device | Device | No | enums | Mood Insights | Yes | Keep |
| Favourites | device | none | Device | No | ≤9 character keys | Home order | Yes | Keep (no second store) |
| Home conversation previews | device | on | Device | No | boolean | Home | Yes | Keep |
| Home Memory Lane details | device | off | Device | No | boolean | Home | Yes | Keep |
| Navigation collapsed | `saathi_navigation_collapsed` | expanded | Browser (all accounts) | No | boolean | Sidebar | n/a | Keep |
| Relax volume, mute, focus intentions | `saathi_relax:<id>` | 0.6, off | Device | No | clamped | Relax | n/a | Keep |
| Reduce motion (new) | device | follow the device | Device | No | system, reduce | `data-motion` on `<html>` | — | Proposal S3 |
| Reminders (new) | `saathi_reminders:<id>` | all off | Device | No | times, days, quiet hours | Foreground reminders | — | Proposal S21 |

Nothing in this table is uploaded automatically, and nothing new is synchronized across devices. Conflict rule after the change: a tab writes a key only if it changed that key itself, and follows other tabs' values through the `storage` event, as `PRIVACY_KEYS` already do. Server-backed choices keep their generation fences.

## Account data inventory

### In the browser

All keys are account-scoped by the JoySide AI account ID (`supabase:<uuid>`) unless marked. Source: `grep saathi_` across [frontend/src](../frontend/src/).

| Key | Holds | Existing export | Existing deletion | Proposed |
| --- | --- | --- | --- | --- |
| `saathi_preferences:<id>` | The preferences above | none | none | Device export; removed on account deletion |
| `saathi_chats:<id>` | Saved conversations: message text, transcripts of voice notes, companion replies, synthesized reply audio (base64) when speech was on, turn status | none | Clear saved chats | Per-conversation delete; device export; tabs follow each other (F3) |
| (memory only) temporary chats, sent recordings | Temporary chat messages and voice-note blobs for retry | n/a | Gone on reload or sign-out | Unchanged |
| `saathi_diary:<id>`, `saathi_diary_backup:<id>` | Device journal; copy of unreadable data | `saathi-diary` v1 JSON, Markdown | Clear journal; remove copy | Wrapped unchanged in device export |
| `saathi_diary_drafts:<id>` | Up to 20 unsaved drafts | none | Remove drafts | Device export |
| `saathi_moods:<id>`, `saathi_moods_backup:<id>` | Check-ins with notes; unreadable copy | `saathi-moods` v1 | Clear; remove copy | Wrapped unchanged |
| `saathi_daily_mood:<id>`, `saathi_moods_legacy:<id>` | Old Home mood value (read once, never written); import marker | none | none | Exported if present; removed on account deletion |
| `saathi_scrapbook:<id>`, `saathi_scrapbook_backup:<id>` | Events, goals, achievements, keepsakes, kept chat moments; unreadable copy | `saathi-scrapbook` v1 | Per record; remove copy | Wrapped unchanged |
| `saathi_relax:<id>` | Volume, mute, focus intentions for open sessions, encouragement counters | none | none | Device export |
| `saathi_name:<id>` | Name from before profiles moved to the server (read at onboarding) | none | none | Exported if present; removed on account deletion |
| `saathi_navigation_collapsed` (not per account) | Sidebar state | n/a | n/a | Left alone |
| BroadcastChannels `saathi-groups:`, `saathi-memory:`, `saathi-relax:`, diary and mood channels | Change notices, no storage | n/a | n/a | Add `saathi-account:<id>` for deletion |

No IndexedDB, Cache Storage, service worker or `sessionStorage` is used. Legacy unscoped `saathi_preferences` and `saathi_chats` may exist from before account scoping; they belong to no account and stay untouched.

### Application database

Source: [models.py](../backend/app/db/models.py), the eight migrations, the repositories and startup pruning in [main.py](../backend/app/main.py).

| Table | Owner key | Holds | Retention today | Existing export / deletion | Proposed for account deletion |
| --- | --- | --- | --- | --- | --- |
| `users` | `id` | Profile | Forever | — | Delete |
| `auth_sessions` | `user_id` | Token hash, email, expiry | 30 days (expired rows removed at sign-in) | Logout deletes one | Delete all first |
| `saved_memories` | `user_id` | Saved details (≤200 chars) | 30/90/365 days, renewable | Export; forget one, companion, all | Delete |
| `memory_settings` | `user_id` | Pause, generation | Forever | — | Delete |
| `usage_events` | `user_id` | Companion, message length, crisis flag, time | **Forever (F6)** | — | Delete; prune at 90 days (S10) |
| `provider_usage_daily` | `user_id`, and `"*"` for totals | Daily counts | 90 days | — | Delete the account's rows only; never the `"*"` totals |
| `game_matches` → `game_participants`, `game_moves` (by `match_id`, no FK) | `user_id` | Engine state (quiz copies, 20 Questions secrets while active), moves, companion lines | Forever | Delete one match | Delete parents and children in one transaction per batch |
| `chat_groups` → members, messages, images, memories (FK cascade, not on SQLite) | `user_id` | Rooms, all messages (newest 2,000 kept), picture (≤512 KiB, re-encoded), group details (90 days), deleted-preset markers | Messages no time limit | Delete room; clear | Delete explicitly, children first |
| `relax_sessions` | `user_id` | Activity records (no user text) | 365 days | Delete one, delete history | Delete all, open ones included |
| `relax_stories` | `user_id` | Generated stories | 30 days | Delete one | Delete, pending rows included |
| `diary_entries`, `diary_settings` | `user_id` | Cloud journal (not end-to-end encrypted), 30-day deletion markers | Entries forever | Export; delete one, all | Delete |
| `mood_checkins`, `mood_settings` | `user_id` | Cloud check-ins and notes, markers | Check-ins forever | Export; delete one, all | Delete |

Group pictures are the only stored media, inside `chat_group_images.data`. Voice notes are transcribed and never written to disk or the database.

### Conversation checkpoints

Only `POST /chat` and `POST /chat/voice` with `remember: true` write checkpoints. Games' table talk and speech, diary and mood Discuss, and Relax talk all run on the uncheckpointed graph (source: `remember=False` in each router). Thread IDs are `<account id>:<history key>` plus `:<conversation id>` (the browser's chat ID); history keys already map legacy persona aliases and category keys to one key per character.

| Backend | Where | Tables |
| --- | --- | --- |
| SQLite (development) | Separate file, `CHECKPOINT_PATH` (default `./checkpoints.db`) | `checkpoints`, `writes` |
| PostgreSQL (production) | The application database | `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations` |

Each holds the live message list (≤12 messages after `finalize`), the inferred `context_trail` (emotion, intent, strategy, topic per turn), memory candidates and every superseded checkpoint (F5). Pending writes live in `writes` / `checkpoint_writes`. The installed savers (langgraph-checkpoint-sqlite 3.1.3, -postgres 3.2.1) both provide `adelete_thread`, which removes a thread's checkpoints, blobs and writes. Only the PostgreSQL saver provides `aprune(keep_latest)`. The graph uses `add_messages`, not `DeltaChannel`, and nothing reads checkpoint history, so keeping only the latest checkpoint changes no behaviour (source). Deleting a `users` row deletes no checkpoint.

### Process memory

Per process, never written down: `RecentAnswers` (temporary-chat answers, two minutes), the AI-notice timer by thread, the one-turn-per-thread guard, hashed rate-limit windows, metrics without content. They expire on their own and are named in the deletion explanation.

### External systems

| System | What JoySide AI sends or keeps there | Lifecycle (provider docs, 26 Dec 2026) | Deletable by JoySide AI |
| --- | --- | --- | --- |
| Supabase Auth | Email, auth user UUID, OTP codes, Supabase sessions (F11) | Admin `DELETE /admin/users/{id}` with admin credentials; `should_soft_delete` defaults to false (hard delete). Whether identities cascade isn't stated. Secret keys (`sb_secret_…`) go on the `apikey` header, are refused from browsers, and legacy `service_role` keys are being deprecated in early 2027. | Yes, with a backend-only secret key (S18) |
| Supabase PostgreSQL | Every table above, checkpoints in production | Daily backups kept 7 (Pro), 14 (Team), up to 30 days (Enterprise); PITR add-on with 7, 14 or 28 days. No documented way to remove rows from a backup. | Live rows only |
| Auth email (Supabase SMTP or custom) | OTP and email-change messages | Built-in provider: 2 emails an hour per project. Production needs custom SMTP. | No |
| Groq | Chat turns (messages, saved-detail notes, confirmed diary or mood excerpts), voice notes for transcription | "By default, Groq does not retain customer data for inference requests"; inputs and outputs may be logged up to 30 days for reliability or abuse investigations unless Zero Data Retention is enabled in Data Controls. No deletion-request process stated. | No. Recommend enabling ZDR (owner action). |
| ElevenLabs | Reply text and Relax story text when speech was on (off by default) | API `DELETE /v1/history/{history_item_id}` exists. The retention page refused automated access, so history retention and zero-retention terms are **unverified**. JoySide AI stores no history item IDs. | No |
| Hosting logs | Request lines, 12-character account hashes, error codes; never message content | Host's retention | No |

## Proposals

Identifiers S1–S24 match the [approval table](#approval-table).

### Profile, language and companions (Phase B)

The profile, language, favourites and Partner implementations work and are reused as they are (S5). Additions: an optional `expected` copy of the profile on `PUT /profile`, so a form opened earlier in another tab gets 409 rather than silently overwriting a newer save (no migration); a caption saying the conversation language changes how companions talk, not the screens; and, for the open "neutral default" question, a suggestion when a gender is picked and Hindi address is still neutral. Explicit language requests in a message keep overriding the saved preference (the language architecture is untouched). Settings, Home and Memory Lane labels still need a native Hindi and Hinglish speaker; they are listed in the manifest. The pronouns field stays an open question because it needs a migration.

### Appearance and accessibility (Phase B)

- **Reduce motion (S3).** One device preference, "Follow my device" (default) or "Reduce motion". It sets `data-motion="reduce"` on `<html>`. The existing global rule in [styles.css](../frontend/src/styles.css) applies to that attribute as well as the media query, and the six components that read `prefers-reduced-motion` in JavaScript (Memory Lane, Relax, Ludo, Tic-Tac-Toe, Would You Rather, Chess) read one shared helper. Relax's own toggle keeps working and still applies.
- **Text size (S4).** Recommend no new control. All font sizes are in `px` across 20 stylesheets, and a CSS `zoom` on the page would not change which layout the media queries pick, so 130% text on a 390 px phone would overflow. Browser zoom does change the layout, and every screen is verified down to 320 px (400% zoom of 1280). Help will explain browser zoom. The alternative, converting every font size to `rem` and adding a size preference, touches every screen.
- Focus indicators and keyboard order are checked in the Phase H keyboard pass, and gaps fixed in CSS. No toggle.
- Audio autoplay: only the deferred Voice Lounge autoplays; Chats never does, so no autoplay setting is added.
- Theme follows other tabs (S1).

### Cross-tab preferences and chats (S1, S2)

Built and tested. Source: [state.js](../frontend/src/lib/state.js), [chatStore.js](../frontend/src/lib/chatStore.js), [App.jsx](../frontend/src/App.jsx).

S1, preferences. A tab writes only the preference keys changed in it (`withStoredChoices`) and takes every other key from storage, so an old tab can't write back a theme, consent or anything else it never changed. Tabs follow each other on `storage`, `focus`, `pageshow` and `visibilitychange`, so a tab that slept through the event catches up when it's shown. Each chat request uses the stricter of this tab's and the stored consent (`consentForRequest`): an old tab can't send `remember` or `save_details` after another tab turned it off. If "Remember our conversations" changed in another tab, the message isn't sent; the tab follows the change and says so. A turn already in flight finishes in the space it started in.

S2, saved chats. Storage events aren't transactional, so nothing relies on them arriving or in order:
- Every write merges with what is stored, by conversation and message ID (`mergeChats`). The newer `changedAt` (or `createdAt`) wins, and a tie keeps this tab's copy. Two tabs writing at once keep both conversations.
- Deleting is recorded before anything is removed, in `saathi_chats_deleted:<id>`: a generation and `clearedAt` for "clear all", and per-chat and per-message tombstones (kept 180 days, at most 500). Loading and merging drop whatever a record covers, so a stale tab's copy can't bring it back.
- A reply checks the generation and tombstones when it arrives. If the chat was cleared or deleted meanwhile, in any tab, the reply is dropped instead of saved.
- If the deletion record can't be written, the clear is refused and says so.

### Memory consent semantics (S6)

The server already enforces saved-detail consent: a turn reads the account-wide pause and generation, retrieval stops when paused, and saving needs the same generation and no pause, under a row lock. That stays as it is. The withdrawal race that remains is F1, fixed by S1. Settings will state each control's exact effect:

| Control | Future storage | Future use | Existing records | Scope |
| --- | --- | --- | --- | --- |
| Remember our conversations: off | No new checkpoints from this browser | Earlier context isn't read; chats are temporary | Kept until deleted | This browser |
| Save a few details: off | No capture from this browser | Not used in this browser's turns either (corrected 26 Dec: the turn reads details only when both remember and save details are on) | Kept | This browser |
| Pause saved details (Memory Lane) | No capture anywhere | Not used anywhere | Kept, hidden from companions | Every device |
| Hide Home previews or Memory Lane details | — | — | Kept; hidden on Home | This browser |
| Clear saved chats / delete a conversation here | — | — | Browser copy removed | This browser |
| Delete server context (new, S7) | — | — | Checkpoints removed | Account |
| Forget saved details (Memory Lane) | — | — | Removed | Account |
| Turn off cloud journal or cloud moods | No uploads | — | Cloud copy kept until deleted | Account |
| Delete cloud entries or check-ins | — | — | Cloud copy removed | Account |

Removing visible history never removes saved details or scrapbook moments unless the user ticks that option, as the clear-chats dialog already does. Moments whose message is gone stay in the scrapbook and say their chat is no longer here (existing `chatOf` behaviour).

### Retention (S9, S10)

| Data | Today | Proposed |
| --- | --- | --- |
| Superseded checkpoints | Forever | **S9a:** after each remembered turn, keep only the thread's latest checkpoint (PostgreSQL `aprune(keep_latest)`; the same deletion written for the SQLite schema and tested against the real saver). A one-time startup pass prunes existing threads. |
| Inactive conversation context | Forever | **S9b:** delete a thread's context after 365 days without a turn (`CONVERSATION_CONTEXT_DAYS`, 30–730). Existing threads count from the day of the upgrade, so none loses time. |
| `usage_events` | Forever | **S10:** remove rows older than `USAGE_RETENTION_DAYS` (90) at startup, as `provider_usage_daily` already is. |
| Everything else | As in the inventory | Unchanged |

All three are new deletions, so none is built without approval. Settings and the docs will state every retention period.

### Conversation deletion (S7, S8)

| Operation | Removes | Request |
| --- | --- | --- |
| Delete this conversation from this browser | One conversation in `saathi_chats` | none |
| Clear saved chats from this browser (exists) | All of the account's saved chats here | none |
| Delete its server context | That thread's checkpoints and pending writes | `DELETE /chat/conversations/{conversation_id}?persona=` |
| Delete a companion's server context | Every thread under that history key, aliases included | `DELETE /chat/conversations?persona=` |
| Delete all server conversation context | Every thread starting with the account ID | `POST /chat/conversations/clear {"confirm":"clear-all"}` |
| Forget saved details (exists) | Memory Lane | existing routes |

Deleting is always allowed, also for a companion no longer available to the profile. A conversation with a reply still pending can't be deleted from that tab (the controls wait, as clearing does now).

**S8, the thread registry.** A small table, `conversation_threads`, records each remembered thread (account, history key, created and last-turn time). It lets Settings count server conversations per companion without opening checkpoint internals, gives S9b its timestamps, and closes the delayed-reply race: a turn records its thread before calling the model, and after the graph finishes it checks the record still exists. If the user deleted the thread meanwhile, on any worker, the turn deletes the checkpoint again and the response says `context_deleted: true`. The browser shows the reply but doesn't keep it if that conversation was deleted here too. Threads from before the upgrade are found by a prefix scan of the checkpoint tables at startup and on every account-wide delete, so nothing is missed.

### Recent authentication (S11, S23)

JoySide AI sessions hold no Supabase tokens, so recent authentication is a fresh email code for the address on the current session:

1. `POST /auth/recent/request {purpose}`. The server takes the email from the session row, never from the request, and calls Supabase `POST /otp` with `create_user: false`, which can't create an account (Supabase source: 422 "Signups not allowed for otp" if the user doesn't exist).
2. `POST /auth/recent/verify {purpose, code}`. Supabase `POST /verify` (type `email`). The returned user ID must equal the session's account UUID and the email must match; otherwise 403. Supabase's tokens are used for nothing and discarded (S13 also revokes them).
3. The server sets `recent_auth_at` (its own clock) and `recent_auth_purpose` on this session's row. The grant is bound to the account and this session, lasts 10 minutes (`RECENT_AUTH_MINUTES`), and covers one purpose: `export` (reusable within the window, for paging), `delete_account` and `email_change` (cleared atomically when used). A new grant replaces the old.

Supabase codes are single-use, and JoySide AI adds `5/hour` code requests and `10/hour` verifications per account on top of the existing per-address limits. Codes, tokens and provider bodies are never logged. Recommended gating (S23): server export, account deletion and email change. Not gated: revoking sessions (it can only sign people out) and deleting server conversation context (consistent with the existing ungated "forget all saved details"). The alternative gates those too.

### Sessions (S12, S13)

New columns on `auth_sessions`: `created_at`, `last_seen_at` (updated at most once an hour, by the existing per-request lookup), `client_label` (a coarse "Chrome on macOS" derived on the server from the User-Agent; no raw User-Agent, no IP, no location), and an index on `user_id`. Sessions from before the upgrade show "Signed in before JoySide AI recorded session details". Each session is addressed by a one-way handle, the first 24 hex characters of `sha256("saathi-session:" + token_hash)`, which is computed, never stored, and reveals neither the token nor its hash.

| Action | Request | Effect |
| --- | --- | --- |
| List sessions | `GET /auth/sessions` | Handle, current flag, created, last active, expires, label |
| Revoke one other session | `DELETE /auth/sessions/{handle}` | Row deleted; that browser's next request gets 401 |
| Sign out other sessions | `POST /auth/sessions/revoke-others` | All but the current one |
| Sign out (exists) | `POST /auth/logout` | Current row deleted, cookie cleared, local data kept |
| Sign out everywhere | `POST /auth/logout-all` | All rows, cookie cleared |

Revocation happens on the server, never by clearing a cookie alone. A request already running on a revoked session finishes; the next one is refused. Sign-out keeps unmounting the account's screen, which aborts its pending turns and clears Home's cache, and never deletes local data; a separate, confirmed "Remove this account's data from this browser" sits beside it.

S13 (optional hardening): right after each successful Supabase verification, JoySide AI calls Supabase `POST /logout?scope=local` with the token it just received, best-effort, so no unused Supabase session is left behind (F11). One extra provider call per sign-in, mocked in tests.

### Secure email change (S14)

Supabase changes email through `PUT /user`, which needs the user's own access token (source: `requireAuthentication`). JoySide AI gets one only at the moment a code is verified, so the change starts in the same request:

1. The user asks for a code (`/auth/recent/request`, purpose `email_change`) and enters it with the new address: `POST /auth/email-change {new_email, code}`.
2. The server verifies the code, checks the user ID, calls `PUT /user {email}` with the fresh token, discards the token and records the pending change in `account_email_changes` (account, new address, requested and expiry time, which confirmations arrived).
3. Supabase emails a code to the new address and, with secure email change on (the default, `secure_email_change_enabled`), also to the current one. The user enters each code with the address it came to: `POST /auth/email-change/confirm {address, code}` calls `POST /verify` (type `email_change`). After the first of two, Supabase answers "Confirmation link accepted. Please proceed to confirm link sent to the other email"; after the last it returns a session whose user carries the new email.
4. Only then does JoySide AI report success: it checks the user ID and email, updates the email on the account's sessions, signs out its other sessions (recommended; alternative: keep them) and removes the pending row. The JoySide AI account ID, `supabase:<uuid>`, doesn't change, so no data moves.

A taken address gets a generic "That address can't be used" (no enumeration). Pending changes expire after `EMAIL_CHANGE_MINUTES` (60), which must not exceed the Supabase project's OTP expiry. Cancelling forgets the pending row; Supabase has no cancel call, so codes already sent stay valid at Supabase until they expire, and a change completed outside JoySide AI still leaves the same account ID. Production needs the "Change email address" template to include `{{ .Token }}` (codes, not links) and custom SMTP. Which code goes to which address couldn't be confirmed from the server source, so the design doesn't depend on it. No live email change is made in development.

### Data export (S15, S16, S17)

**Device export (S15)**, built in the browser with no request: one file, `saathi-device-export` version 1, with `exported_at`, the account ID, and sections that embed each store's existing format unchanged (`saathi-diary` v1, `saathi-moods` v1, `saathi-scrapbook` v1), plus saved chats, drafts, preferences, Relax local data and legacy values. Synthesized audio is left out by default (a tick-box includes it). A store that can't be read appears as `unreadable` with its raw text; nothing is rewritten or repaired by exporting. The manifest lists included, excluded and unreadable sections and says other browsers' data isn't included.

**Server export (S16)** needs a recent `export` grant. `GET /account/export` returns a manifest (categories, counts, `as_of`). `GET /account/export/{category}?cursor=&limit=` returns pages, with `Cache-Control: no-store`, explicit field allowlists and the account's rows only. Categories: profile; sessions (metadata only); server preferences (pause, cloud switches); saved details (existing export); server conversation context (per thread: companion, conversation ID, last turn and the user and companion message text in the latest checkpoint, at most 12 messages, labelled as recent context, not full history); games (match summaries, companions, moves, results; never engine state, which holds 20 Questions secrets and quiz answers); groups, members, messages (paged per group), group details and the picture (base64); Relax sessions and accepted stories; cloud journal and cloud moods (existing exports); usage (daily counts and `usage_events`). Never exported: token hashes, recent-auth fields, OTP codes, keys, system prompts, `context_trail` and memory candidates (listed as excluded internal state, removed with the context), deletion markers, other accounts' rows, global totals. Pages read committed snapshots and follow stable cursors, so an export made while the account changes can miss or include late changes; the manifest says so. A failed or skipped page marks that category `partial` or `failed`, never success.

**Combined export (S17)** is assembled in the browser from the two: `saathi-account-export` version 1, every category labelled `device` or `server`, device and cloud copies of diary and mood kept apart, and a manifest of included, missing, failed and partial sections. Nothing local is uploaded, no archive library is added, and no export file is kept on the server.

### Account deletion (S18–S20, S24)

Deleting the `users` row is never the deletion. The design is a durable lifecycle record that every path respects, two erasure passes around a drain window, and provider deletion last.

**Confirmation.** Settings explains what is deleted, what isn't (other devices, downloaded exports, backups, provider logs), offers an export first without requiring it, and asks for a recent `delete_account` grant plus typing "delete my account". The wording stays factual and never suggests companions are affected.

**State machine** (`account_deletions`, one row per account):

| Stage | What happens | Transaction | On failure or restart |
| --- | --- | --- | --- |
| 1. `fence` | In one transaction: insert the row (`pending`), delete every `auth_sessions` row of the account, consume the grant. | One | Nothing happened; the user can retry. |
| 2. `erase` | First pass over every account-owned store (order below), each step its own short transaction, batched. | Per step | Row stays `pending`; the runner retries the pass. Every step is idempotent. |
| 3. `drain` | Wait `ACCOUNT_DELETION_DRAIN_SECONDS` (600) so requests that were already running finish. | — | Survives restarts (`next_run_at`). |
| 4. `final_erase` | The same pass again, catching anything a delayed reply, game move, group generation, story or memory write saved after stage 2. | Per step | Retried. |
| 5. `provider` | Supabase `DELETE /admin/users/{uuid}` (hard delete). 404 counts as done. | — | Retried with backoff (1 min, 5 min, 30 min, 2 h, then daily); `last_error` keeps a code only. |
| 6. `done` | `status = completed`, `completed_at` set. | One | — |

The fence: `current_account` refuses any session of an account with a `pending` row (one primary-key lookup per request), and `verify-code` refuses to create a session for it ("This account is being deleted"). After completion the Supabase user is gone, so signing in with the same email creates a new, empty account with a new ID.

**Erase order.** 1 `auth_sessions`; 2 `account_email_changes`; 3 checkpoint threads (registry plus a prefix scan of `checkpoints` and `writes` / `checkpoint_writes`, each through `adelete_thread`), then `conversation_threads`; 4 `saved_memories`, `memory_settings`; 5 game matches in batches (delete matches returning IDs, then their participants and moves, in one transaction, the same order `delete_match` uses so a concurrent move fails its version check); 6 groups in batches (replies, messages, details, picture, members, then rooms, preset markers included); 7 `relax_sessions`, `relax_stories`; 8 `diary_entries`, `diary_settings`; 9 `mood_checkins`, `mood_settings`; 10 `usage_events` and the account's `provider_usage_daily` rows (never `"*"`); 11 `users`. Child rows are deleted explicitly because SQLite doesn't enforce cascades (F12).

**The runner (S24).** A small asyncio loop started in the app's lifespan wakes every 60 seconds, claims due rows with a lease (`claimed_until`, a conditional update, so workers never run the same deletion twice) and runs the next stage. Startup also resumes anything due. No queue, Redis or new service. Alternative: no loop, run due work only at startup and at the next sign-in attempt, which can leave a deletion waiting for days on a quiet server.

**Supabase credentials.** A new backend setting, `SUPABASE_SECRET_KEY` (`sb_secret_…`, sent only on the `apikey` header as Supabase documents), never in a `VITE_` variable, the bundle, logs, exports or CI. Offline mode refuses the call like every other egress. Without the key, deletion is refused with "Account deletion isn't available on this deployment yet" rather than started and left half-done. For development only, `ACCOUNT_DELETION_PROVIDER=skip` completes deletions without the provider stage and says so in the response.

**Retained after deletion.** The `account_deletions` row: account ID, stage, attempts, error code and timestamps, no email or content, kept 35 days after completion (`ACCOUNT_DELETION_MARKER_DAYS`, longer than the longest daily-backup retention of 30 days) so a restored backup can be reconciled (S19), then removed. Pseudonymous log lines per the host's retention. Global usage totals with no account. Supabase backups (7–30 days) and PITR (up to 28), Groq's reliability logs (up to 30 days, none with ZDR), ElevenLabs history (unverified). The response and the docs name each.

**Backups (S19).** Restoring a backup brings deleted rows back, including Supabase's own auth users when the application shares the Supabase database. An operator command, `python -m app.accounts replay-deletions`, re-runs erasure for every completed marker newer than the restore point. The runbook: export the markers before restoring, restore, replay. JoySide AI can't remove rows from existing backups and won't claim to.

**This browser (S20).** After the server accepts the deletion, the browser removes the account's keys by explicit name (never `localStorage.clear()`), writes a one-day `saathi_account_deleted:<id>` stamp that the account's write paths check, and posts on `saathi-account:<id>` so other tabs sign out without writing. Other browsers and devices can't be reached; the final screen says so.

### Notifications (S21)

V1.0 delivers reminders only while a JoySide AI tab is open: an in-app banner, plus a browser notification if the user granted permission by pressing a button (never on opening Settings). Reminder kinds: mood check-in, diary, a Relax activity, a dated scrapbook event, and one custom label. Each has a time and days; quiet hours skip reminders inside them; times are wall-clock in the device's current zone, so travel and daylight saving follow the device. Settings, schedule and custom labels stay in `saathi_reminders:<id>`; nothing is sent to the server. One tab fires each reminder (a claimed stamp per reminder and minute). Browser notifications say "A reminder you set in JoySide AI" unless the user chooses to show details, because they appear on lock screens. Permission state is read each time; denied or revoked falls back to the banner. Missed reminders aren't replayed, no streaks are counted, and no text says a companion misses the user. Labels in Settings: "Only while JoySide AI is open in this browser." Web Push (service worker, VAPID keys, stored subscriptions, a sender) and email reminders need new infrastructure and stay out.

### Help and support (S22)

Help answers, from the implementation: email codes and account access; what companions remember and the controls above; device versus cloud storage; export and deletion and their limits; voice (voice notes on, spoken replies off in this release); AI limitations (companions can be wrong, aren't professionals, crisis replies give Tele-MANAS 14416). No contact address or feedback form is shown until the project owner provides a working channel. Before public launch JoySide AI still needs a privacy policy and terms, a support contact, a legal review of these flows, custom SMTP, Groq ZDR and the ElevenLabs terms checked. Technical protections aren't presented as legal compliance.

## New and changed APIs

The Phase A proposal. What was built differs for deletion: see [account deletion](#account-deletion-as-built) and [conversation generations](#conversation-generations).

| Method and path | Auth | Phase |
| --- | --- | --- |
| `PUT /profile` (optional `expected`) | Session, Origin | B |
| `GET /chat/conversations/summary` (counts per companion, no text) | Session | C |
| `DELETE /chat/conversations/{conversation_id}?persona=` | Session, Origin | C |
| `DELETE /chat/conversations?persona=` | Session, Origin | C |
| `POST /chat/conversations/clear` | Session, Origin | C |
| `POST /auth/recent/request`, `POST /auth/recent/verify` | Session, Origin, per-account limits | D |
| `GET /auth/sessions`, `DELETE /auth/sessions/{handle}`, `POST /auth/sessions/revoke-others`, `POST /auth/logout-all` | Session, Origin on writes | D |
| `GET /auth/email-change`, `POST /auth/email-change`, `POST /auth/email-change/confirm`, `DELETE /auth/email-change` | Session, Origin, grant on start | D |
| `GET /account/export`, `GET /account/export/{category}` | Session, `export` grant, `no-store` | E |
| `POST /account/deletion` | Session, Origin, `delete_account` grant, typed confirmation | F |

No Settings, export or deletion request calls a model. New settings go in [.env.example](../backend/.env.example) with comments and no values for secrets: `SUPABASE_SECRET_KEY`, `RECENT_AUTH_MINUTES`, `RATE_LIMIT_RECENT_CODE`, `RATE_LIMIT_RECENT_VERIFY`, `EMAIL_CHANGE_MINUTES`, `ACCOUNT_DELETION_DRAIN_SECONDS`, `ACCOUNT_DELETION_MARKER_DAYS`, `ACCOUNT_DELETION_PROVIDER`, `CONVERSATION_CONTEXT_DAYS`, `CHECKPOINT_KEEP_LATEST`.

## Proposed migrations

The Phase A proposal. Email change was deferred, so the thread and deletion revisions became `0010` and `0011`; their final schemas and the amendments are in [account deletion as built](#account-deletion-as-built).

Four revisions, so each can be approved on its own. All follow the existing pattern ([0008](../backend/app/db/migrations/versions/0008_memory_lane.py)): idempotent on SQLite (DDL runs outside the transaction there), a partial table with the wrong columns stops the upgrade, and `alembic check` must show no drift. Startup migration (`DB_AUTO_MIGRATE`) runs them only on databases the worktree's own servers open, which are disposable.

| Revision | Why | Change | Defaults and backfill | Downgrade | Privacy | Size |
| --- | --- | --- | --- | --- | --- | --- |
| `0009_auth_session_details` | S11, S12 | `auth_sessions` + `created_at TIMESTAMPTZ NULL`, `last_seen_at TIMESTAMPTZ NULL`, `client_label VARCHAR(48) NULL`, `recent_auth_at TIMESTAMPTZ NULL`, `recent_auth_purpose VARCHAR(24) NULL`; index `ix_auth_sessions_user_id (user_id)` | All NULL; no backfill; existing sessions keep working | Drops the index and columns; sessions stay valid, grants are lost | A coarse browser label and times per session | ~120 B a session |
| `0010_email_changes` | S14 | New `account_email_changes`: `user_id VARCHAR(80) PK`, `new_email VARCHAR(254) NOT NULL`, `requested_at`, `expires_at TIMESTAMPTZ NOT NULL`, `current_confirmed`, `new_confirmed BOOLEAN NOT NULL DEFAULT false`; index on `expires_at` | Empty | Drops the table; pending changes are forgotten (they expire at Supabase) | A new address for at most an hour | One row per pending change |
| `0011_conversation_threads` | S8, S9b | New `conversation_threads`: `thread_id VARCHAR(320) PK`, `user_id VARCHAR(80) NOT NULL`, `history_key VARCHAR(32) NOT NULL`, `created_at`, `updated_at TIMESTAMPTZ NOT NULL`; indexes `(user_id, updated_at)` and `(updated_at)` | Empty; existing threads adopted at startup from the checkpoint store with `updated_at` = adoption time | Drops the table; checkpoints untouched | Thread IDs already contain the account ID; no text | ~150 B a conversation |
| `0012_account_deletions` | S18, S19 | New `account_deletions`: `user_id VARCHAR(80) PK`, `status VARCHAR(16) NOT NULL`, `stage VARCHAR(24) NOT NULL`, `attempts INTEGER NOT NULL DEFAULT 0`, `last_error VARCHAR(48) NULL`, `provider_status VARCHAR(24) NULL`, `requested_at`, `next_run_at`, `updated_at TIMESTAMPTZ NOT NULL`, `claimed_until`, `completed_at TIMESTAMPTZ NULL`; indexes `(status, next_run_at)` and `(completed_at)` | Empty | Refused while any row is `pending`; otherwise drops the table and its markers | Account ID and times only, 35 days after completion | ~100 B a deletion |

Each is tested on temporary SQLite files and a disposable PostgreSQL 18 cluster: fresh install, upgrade from `0008` with populated synthetic rows, rerun, downgrade and upgrade again. The owner's databases are never opened.

## Threat model

| Threat | Today | After the proposals |
| --- | --- | --- |
| Session theft, replay | HttpOnly, Secure, hashed tokens, 30-day expiry | Plus session list and remote revocation; sensitive actions need a fresh email code |
| Session fixation | New token at every sign-in | Unchanged |
| CSRF | Origin check on every write, SameSite=Lax | Same on every new route |
| Cross-account access, IDOR | Account-scoped queries; foreign IDs answer 404 | Same for sessions (handles computed only over the caller's rows), threads (prefix is the caller's ID), exports |
| OTP brute force, replay | Supabase single-use codes; per-address and per-email limits | Plus per-account limits on recent-auth codes and verifications |
| Account enumeration | Sign-in always answers "code sent" | Recent auth sends only to the session's own email; email change answers generically |
| Accidental account creation | `create_user: true` at sign-in | Recent auth uses `create_user: false` |
| Unauthorized email change, export, deletion | Not possible (features absent) | Purpose-bound, 10-minute, session-bound grant; single use for change and deletion; user ID checked against the provider |
| Privileged key exposure | No privileged key exists | Backend-only setting, `apikey` header only, never logged or exported; Supabase refuses secret keys from browsers |
| Stale tabs restoring consent or data | F1–F3 | S1, S2, S20 |
| Delayed replies recreating deleted context | Possible | Registry check after each turn (S8); drain and second pass for account deletion |
| Concurrent deletion races | — | Fence first, idempotent passes, worker lease, game version lock, group lease |
| Partial provider failure | — | Durable stages with retries; never reported complete early |
| Resurrection after sign-in or restore | — | Pending accounts can't sign in; markers and replay after restore |
| Corrupted browser storage | Stores refuse to overwrite unreadable data and keep a copy | Exports include unreadable data as text and never repair |
| Private data after logout | Account screen unmounts, pending turns abort, Home cache cleared; local data stays by design | Plus an explicit, confirmed "remove from this browser" |
| Logging sensitive data | Never message, diary, mood or detail content | Also never codes, tokens, provider bodies or export contents |

## Implementation and test plan

After approval the phases run in order, each with its tests before the next starts:

- **B** S1 S3 S4 S5 (+ copy fixes F7 F8 F13). Tests: preference ownership in `state.test.js`; two-tab scenarios and reduce motion in `interactions.test.js`; profile 409 in `test_profile*.py`.
- **C** S2 S6 S7 S8 S9 S10. Tests: chat-list merge and clear stamp; `test_conversation_context.py` (one, companion, all, legacy aliases, delete during a turn, other accounts untouched, retention, pruning against the real SQLite saver); PostgreSQL smoke for prune and delete.
- **D** S11 S12 S13 S14 S23 with `0009`, `0010`. Tests: `test_recent_auth.py` (wrong, expired, reused code; other account's code; expiry; purpose mismatch; limits; `create_user: false`), `test_sessions.py` (list, revoke one, others, all, current refused, other accounts' handles 404), `test_email_change.py` (two confirmations, expiry, cancel, taken address, provider failure, sessions updated).
- **E** S15 S16 S17. Tests: allowlists (no hash, secret, other account), paging, partial failure, account switch mid-export, unreadable storage, sample export fixture.
- **F** S18 S19 S20 S24 with `0011`, `0012`. Tests: `test_account_deletion.py` (missing confirmation or grant, expired grant, coverage of every table, children, checkpoints, sessions, other accounts and `"*"` totals untouched, provider failure and retry, database failure mid-pass, restart resume, concurrent requests, sign-in refused, writes after stage 2 removed by stage 4); `smoke_postgres_account.py` with two synthetic accounts holding rows in every table, failures injected between stages and a backend restart, both databases inspected directly.
- **G** S21 S22. Tests: `reminders.test.js` (opt-in default, quiet hours, zone change, permission denied and revoked, one tab fires, cancelled reminders).
- **H** Full suites with `-W error`, offline evaluations, Chess Engine, PostgreSQL smoke, egress, link check, `git diff --check`; headless Chrome under the dev server and the production build at 1440, 1280, 1024, 820, 768, 390, 360, 320 px, light and dark, synthetic accounts only, screenshots kept outside the repository.

Every provider call is mocked; offline mode stays on in tests and scratch servers. No real email, OTP, Supabase admin call, Groq or ElevenLabs request is made.

## Approval table

| ID | Existing behaviour | Issue | Proposed solution | Recommendation | Alternatives | Risks | Migration | Provider requirement | Compatibility |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | Whole-object preference writes; 9 keys protected | F1, F2: stale tabs revert consent and other choices | All keys write-if-changed-here and follow other tabs | Approve | Protect only `remember`, `saveDetails`, `diaryPreviews` | Remember switch from another tab mid-turn (handled) | None | None | Same key and format |
| S2 | Each tab writes its whole chat list | F3: cleared chats come back; concurrent tabs lose messages | Follow `storage` events, merge by ID, clear stamp | Approve | Only block writes after a clear | Merge bugs (tested) | None | None | Same key; stamp is additive |
| S3 | Global CSS honours the OS setting; Relax toggle | No app-wide choice | "Reduce motion" device preference | Approve | Keep OS-only | Missed animations (audited) | None | None | Relax toggle kept |
| S4 | Fonts in px | No text-size control | Document browser zoom; no control | Approve | px→rem in 20 files plus a size setting | Alternative touches every screen | None | None | — |
| S5 | Profile works; last write wins | Stale form overwrites | Optional `expected` → 409; captions; gender→address hint | Approve | Leave as is | Old clients send no `expected` (still accepted) | None | None | Field optional |
| S6 | Server pause and fence; vague copy | Users can't tell storage, use, hiding and deletion apart | Exact-effect table in Settings | Approve | — | Copy needs native review | None | None | — |
| S7 | No server context deletion | F4 | Delete one, companion, all | Approve | Only "delete all" | Deleting during a turn (S8) | None (with S8: `0011`) | None | Thread IDs unchanged |
| S8 | No thread record | Delayed replies recreate deleted context; no timestamps | `conversation_threads` + post-turn check | Approve | Prefix scans only, no race protection | One extra write per remembered turn | `0011` | None | Old threads adopted |
| S9 | Checkpoints forever | F5 | a) keep latest checkpoint; b) 365-day inactivity | Approve both | a only; b only; none | a couples to SQLite schema (tested) | b uses `0011` | None | Live state unchanged |
| S10 | `usage_events` forever | F6 | Prune at 90 days | Approve | Delete the table's writes entirely | None found (never read) | None | None | — |
| S11 | No re-verification | Sensitive actions need proof | Email code, `create_user: false`, session-bound grant | Approve | Typed confirmation only (weaker) | Built-in SMTP's 2 emails/hour | `0009` | Custom SMTP in production | Additive |
| S12 | Sessions invisible | F10 | List, revoke one, others, all | Approve with label | Times only, no label | Label is new data (coarse) | `0009` | None | Old sessions shown as such |
| S13 | Supabase sessions left open | F11 | Best-effort `logout?scope=local` after verify | Approve | Leave | One more call per sign-in | None | None | — |
| S14 | Placeholder | No email change | Code → `PUT /user` → confirm codes; sign out others | Approve | Admin API change (needs secret key, skips confirmation); keep other sessions | Template and SMTP setup | `0010` | Template with `{{ .Token }}`, custom SMTP | Account ID unchanged |
| S15 | Per-store exports | No single device export | `saathi-device-export` v1 wrapping store formats | Approve | — | Large chat lists (streamed into a Blob) | None | None | Store formats unchanged |
| S16 | Per-feature exports | No server export | Paged, allowlisted, `export` grant | Approve with recent context, without internal state | Include `context_trail`; omit context | Size of group pictures | None | None | Existing exports untouched |
| S17 | — | — | Combined in the browser | Approve | Server-built archive (uploads nothing anyway, but stores a file) | — | None | None | — |
| S18 | None | F9 | Durable lifecycle, fence, two passes, provider last | Approve | Single pass without drain (unsafe) | Drain delays completion 10 min | `0012` | `SUPABASE_SECRET_KEY` | Unrelated accounts untouched |
| S19 | — | Restore resurrects | 35-day markers + replay command | Approve | No markers (document only) | Markers hold account IDs | `0012` | — | — |
| S20 | — | Local data after deletion | Explicit key removal, stamp, broadcast | Approve | Leave local data | Other devices unreachable (stated) | None | None | — |
| S21 | Placeholders | No reminders | Foreground, device-local, opt-in | Approve | Web Push; email | Fires only while open (stated) | None | None | — |
| S22 | Three answers | Thin, no channel | Accurate help; no contact until provided | Approve | — | Owner to supply a channel | None | None | — |
| S23 | — | Which actions need a code | Export, deletion, email change | Approve | Also sessions and context deletion | — | — | — | — |
| S24 | No background work | Deletions must finish without a restart | In-process 60 s loop with a database lease | Approve | Startup and sign-in only | A loop in every worker (lease handles it) | — | — | Cancelled cleanly on shutdown |

Owner actions outside the code: choose S1–S24; provide a support channel; enable Groq ZDR; check ElevenLabs' retention terms; set up custom SMTP and the email-change template; create the Supabase secret key for production only; approve any live provider check separately.

## Revised deletion and fencing design

Written after the owner's review, which rejected a fixed drain window as the main protection. This design waits for acceptance before `0010` and `0011` are created. The email-change revision is deferred, so the numbers shift down by one.

**`0009_auth_session_details` (final).** No more fields are needed than proposed. The public session handle is computed, not stored. A single-use grant is consumed by one conditional `UPDATE auth_sessions SET recent_auth_at = NULL, recent_auth_purpose = NULL WHERE token_hash = ? AND recent_auth_purpose = ? AND recent_auth_at > ?`, and only the request that gets rowcount 1 may proceed. That works on both SQLite and PostgreSQL, so two concurrent requests can't both use one grant.

**`0010_conversation_threads` (revised):**
- Columns:
  - `thread_key VARCHAR(320)`: primary key, today's thread ID, unchanged.
  - `user_id VARCHAR(80)`: the exact owner.
  - `history_key VARCHAR(32)`.
  - `generation INT NOT NULL DEFAULT 1`.
  - `deleted_generation INT NOT NULL DEFAULT 0`: the highest generation the user deleted.
  - `purged_generation INT NOT NULL DEFAULT 0`: the highest generation verified empty in the checkpoint store.
  - `created_at`, `updated_at`.
- Indexes: `(user_id)` and `(deleted_generation, purged_generation)`.
- **Checkpoint IDs.** Generation 1 keeps today's ID. Generation g ≥ 2 uses `<account>:~<g>:<history key>[:<conversation id>]`. The `~` sits where only a registered history key can appear, so no client-chosen conversation ID can produce it.
- **Fence at the write boundary.** The SQLite and PostgreSQL savers are subclassed. Every `aput` and `aput_writes` runs inside an application-database transaction that:
  1. runs `UPDATE conversation_threads SET updated_at = now WHERE thread_key = ? AND user_id = ? AND generation = ? AND deleted_generation < ?`, which takes a row lock on PostgreSQL and the database write lock on SQLite. Exactly one row must match.
  2. checks that the account has no deletion record.
  3. only then calls the saver.

  The lock is released when the saver has committed. A refused write raises `conversation_deleted`, and the turn fails rather than writing.
- **Deleting a conversation.** One transaction sets `deleted_generation = generation`. That `UPDATE` waits for any in-flight fenced write, so no older generation can write after it commits. Then the supported `adelete_thread` runs for every generation from `purged_generation + 1` to `deleted_generation`, removing checkpoints, blobs and pending writes. A read-only count of the saver's tables must find no rows for those IDs before `purged_generation` is set. A crash anywhere leaves `purged_generation < deleted_generation`, and the worker repeats the purge.
- **A new turn in a deleted conversation** sets `generation = deleted_generation + 1` and writes under a new ID, so a pending purge can never touch it.
- **Existing threads** are adopted at startup from the checkpoint tables by exact parsing (`supabase:<uuid>:<registered history key>[:…]`). Anything else is counted and left alone. Adopted threads start at generation 1 with `updated_at` set to the adoption time, so none expires early.

**`0011_account_deletions` (revised):**
- Columns:
  - `user_id`: primary key.
  - `status`: pending or completed.
  - `stage`.
  - `attempts`.
  - `last_error`: a code only.
  - `provider_status`.
  - `status_token_hash VARCHAR(64)`.
  - `requested_at`, `next_run_at`, `updated_at`, `completed_at`.
  - `claim_id VARCHAR(36)`, `claimed_until`.
- Indexes: `(status, next_run_at)` and `(completed_at)`.
- **Account fence on every database write.**
  - `current_account` puts the account and session hash in a context variable.
  - A SQLAlchemy `before_commit` hook runs on every commit made while serving that request, so every router, service and `SessionLocal()` use is covered: Chats, saved details, games, groups, Relax, journal, moods, profile, usage and sessions.
  - On PostgreSQL it first takes `pg_advisory_xact_lock_shared` on the account. It then requires that no deletion record exists and that the session row still exists, read `FOR SHARE`, and otherwise raises so the transaction rolls back.
  - Sign-in checks the deletion record before creating a session.
  - Deletion work and logout run with the fence explicitly lifted.
- **Starting a deletion** is one transaction:
  - take `pg_advisory_xact_lock` (exclusive) on the account;
  - insert the record;
  - set `deleted_generation = generation` on all the account's threads;
  - delete every session, which also removes every recent-authentication grant.

  On PostgreSQL, writers that passed the fence before this commit finish first and are erased by the passes that follow; writers that arrive later are refused. On SQLite the database-wide write lock gives the same order.
- **Then:**
  1. an erase pass over every account table, batched;
  2. a checkpoint purge across registry rows plus an exact-prefix scan of the checkpoint tables, verified empty;
  3. a verification pass that counts every table;
  4. Supabase hard delete;
  5. completion.

  No waiting period is offered as proof. The verification pass is defence in depth.
- **Worker.**
  - An in-process loop runs every 60 seconds.
  - It claims a deletion with a conditional update that sets `claim_id` and `claimed_until` (five minutes). Each stage writes back only if `claim_id` still matches, so a worker whose lease expired can't overwrite progress.
  - No transaction is open during the provider call.
  - Backoff runs 1 min, 5 min, 30 min, 2 h, 6 h, then daily. After 10 attempts it logs `account_deletion_stuck` and keeps retrying daily.
  - Startup resumes due work, and shutdown cancels the loop.
- **Status without a session.** The deletion response carries a random token whose SHA-256 is stored. `GET /account/deletion/status` with that token returns the status, stage and timestamps, and nothing personal.
- **Provider.**
  - Without `SUPABASE_SECRET_KEY`, account deletion is unavailable and Settings says so.
  - `ACCOUNT_DELETION_PROVIDER=skip` is accepted only with insecure cookies and localhost-only origins. Otherwise startup refuses, so the skip can't reach production.
- **Backups.**
  - Markers are kept for `ACCOUNT_DELETION_MARKER_DAYS`, default 60: twice the longest Supabase daily-backup horizon. The deployment must set it to at least the verified horizon plus 14 days.
  - A restore can lose the markers along with the data. So before any restore, the operator exports the ledger with `python -m app.accounts ledger export`.
  - After the restore, and before reopening, `python -m app.accounts reconcile <ledger>`:
    - deletes every restored session;
    - reinserts the markers;
    - reapplies erasure, checkpoints included, and the provider deletion;
    - verifies that each account is gone.
  - A ledger that survives losing the live database, such as an append-only private storage bucket, is an infrastructure requirement for the owner to decide on. It isn't added here.

## As built (26 December 2026)

Evidence: **tested** means an automated test covers it (offline, synthetic data, mocked providers); **source** means read in the code but not covered by a test; **not live** means no real Supabase, Groq or ElevenLabs request was made. No real email code was sent and no real account was touched.

| Item | What works | Evidence |
| --- | --- | --- |
| S1, S2 cross-tab preferences and chats | [As described above](#cross-tab-preferences-and-chats-s1-s2) | Tested (browser unit and interaction tests) |
| S3 reduce motion | "Reduce motion" in Appearance sets `data-motion="reduce"` on `<html>`; one helper ([motion.js](../frontend/src/lib/motion.js)) serves Chess, Ludo, Tic-Tac-Toe, Would You Rather, Memory Lane and Relax; the device setting still applies; Relax's own toggle still works and shows when Settings reduces motion | Tested |
| S4 text size | No new control. Appearance and Help explain browser zoom | Source |
| S5 profile conflicts | `PUT /profile` with `expected`: one conditional `UPDATE` compares every field and changes the row only if it still matches; otherwise 409 `profile_changed` with the current profile, which the form shows. Without `expected` (old clients), the old upsert | Tested, including 6 concurrent saves with exactly one winner |
| S6 privacy copy | Remember, saved details, clear chats, Privacy and Notifications say what each control changes and where. "Companion updates" removed | Tested (wording asserts) |
| S10 usage retention | `usage_events` older than `USAGE_RETENTION_DAYS` (90) are deleted at startup with the daily totals. The crisis flag is no longer written and is cleared on existing rows: nothing read it. Budgets and global totals are unchanged | Tested |
| S11, S12 confirmation and sessions | [Below](#recent-confirmation-and-sessions-s11-s12) | Tested with Supabase mocked; not live |
| S15–S17 exports | [Below](#exports-s15-s17) | Tested |
| S20 remove from this browser | [Below](#removing-data-from-this-browser-s20) | Tested |
| S22 Help | Answers for codes, zoom and motion, sessions, downloads and removal, and account deletion (available once the server is set up for it) | Source |
| S7, S8, S18, S19, S23 (deletion part), S24 | Conversation generations and context deletion, the account fence, account deletion with ledger, worker, status page and reconciliation: [Account deletion](#account-deletion) | Tested offline (provider mocked) and on disposable PostgreSQL; browser-checked; not live. Release blocker |
| S9a, S9b, S13, S14, S21 | Deferred by the owner. Shown as planned or not shown | — |

### Browser storage

The keys JoySide AI keeps for an account are listed in [the inventory](#in-the-browser). This work adds two:

| Key | Holds | Written by |
| --- | --- | --- |
| `saathi_chats_deleted:<id>` | Generation, `clearedAt`, chat and message IDs with deletion times (no text) | Clearing chats or discarding a message ([chatStore.js](../frontend/src/lib/chatStore.js)) |
| `saathi_account_removed:<id>` | The time this account's data was removed from this browser | [deviceData.js](../frontend/src/lib/deviceData.js) |

Both are left out of the device export. `saathi_account_removed:<id>` stays after removal (an account ID and a time, nothing else) because a tab that was asleep may wake much later.

### Recent confirmation and sessions (S11, S12)

Source: [api/sessions.py](../backend/app/api/sessions.py), [services/sessions.py](../backend/app/services/sessions.py), [repositories/sessions.py](../backend/app/repositories/sessions.py), [ConfirmCode.jsx](../frontend/src/components/settings/ConfirmCode.jsx), [AccountSessions.jsx](../frontend/src/components/settings/AccountSessions.jsx). Migration `0009_auth_session_details` adds five nullable columns and an index to `auth_sessions` ([DATABASE](DATABASE.md)).

**Confirming with a code.**
- `POST /auth/recent/request {purpose}` sends a code to the email on the current session, never one from the request, through Supabase `POST /otp` with `create_user: false`, so no provider account can be created.
- `POST /auth/recent/verify {purpose, code}` verifies it through Supabase. The returned user ID must equal the account's Supabase UUID and the email must match, or the answer is a generic 400. Supabase's tokens are discarded.
- The grant is written to this session's row with the server's clock: `recent_auth_at` and `recent_auth_purpose`. It covers one purpose (`export`, `sessions`, `conversations` for deleting server context, or `delete_account`), this session and this account, for `RECENT_AUTH_MINUTES` (default and maximum 10). A new grant replaces the old one. Revoking or signing out the session removes it.
- Every purpose but `delete_account` is reusable within the window (an export takes many page requests). Reuse is limited to the session that confirmed: another browser, another account or a stolen code can't use the grant, it ends with the window (server clock), it's replaced by a grant for any other purpose, and it's deleted with the session row when that session signs out, is revoked or the user signs out everywhere. Single-use consumption is built for account deletion: one conditional `UPDATE` clears the grant, and only the request that changed the row may proceed. Eight concurrent attempts give exactly one success in the tests.
- Limits: the existing per-IP and per-address OTP limits, plus `RATE_LIMIT_RECENT_AUTH_ACCOUNT` (5/hour) and `RATE_LIMIT_RECENT_VERIFY_ACCOUNT` (10/hour) per account. Errors don't say whether an address exists. Codes, tokens and provider bodies are never logged.
- Accounts not from email sign-in get 409; there is no code to send.

**Sessions.**
- `GET /auth/sessions` lists the account's live sessions: a handle (the first 24 hex characters of `sha256("saathi-session:" + token_hash)`, computed, never stored), whether it's this one, a coarse label such as "Chrome on macOS" made at sign-in, and created, last-active and expiry times. Sessions from before `0009` show "unknown". No token, hash, raw User-Agent or IP is stored or returned.
- `last_seen_at` is updated at most once an hour, by the existing per-request lookup.
- `DELETE /auth/sessions/{handle}`, `POST /auth/sessions/revoke-others` and `POST /auth/logout-all` need a `sessions` grant. They delete the rows, so the next request from those browsers gets 401. Ending the current session goes through Sign out (409 `current_session` otherwise).
- Limitation: a request that passed authentication just before a revocation can still finish. The next one is refused.

### Exports (S15-S17)

Settings › Privacy and data › Download your data. Source: [accountExport.js](../frontend/src/lib/accountExport.js), [AccountData.jsx](../frontend/src/components/settings/AccountData.jsx), [api/account.py](../backend/app/api/account.py), [services/account_export.py](../backend/app/services/account_export.py).

- **This browser's copy** (`saathi-device-export` v1) needs no code and makes no request. It reads this account's keys only, by explicit name. Each category records its source, whether it was included, and whether it was empty, unreadable (the raw text is kept as it was) or couldn't be read at all (a partial failure). Deletion records, the sidebar state and other accounts' keys are left out.
- **The server export** needs an `export` grant. `GET /account/export` describes the categories, exclusions and limitations. `GET /account/export/{category}?cursor=` returns pages with keyset cursors, every query scoped to the signed-in account, explicit field allowlists and `Cache-Control: no-store`. Categories: account (profile, sessions, pause and cloud settings), saved details, cloud diary, cloud moods, conversation context, groups (members, messages, details, picture), games (the public match view), Relax Together (sessions, stories), usage (events and daily counts). Conversation context is the user and companion text in the latest checkpoint of each remembered chat, labelled as not the complete history; partner conversations are left out for profiles under 18 and counted. Never exported: tokens, hashes and codes; prompts; inferred mood, intent and topic notes; the crisis flag; game engine state (secrets, quiz answers); internal IDs and limits.
- **The combined file** (`saathi-account-export` v1) is assembled in the browser from the two: the server parts under `account_data`, this browser's under `this_browser`, and one manifest whose categories each say `account` or `this browser`. Export requests are GETs with no body, so nothing kept in this browser is uploaded, and the server keeps no file.
- A category that fails part-way keeps the pages that arrived, is marked `complete: false` and listed under `partial_failures`; the rest carry on and the message names what's incomplete. If the confirmation runs out, the code is asked for again. `RATE_LIMIT_EXPORT` (300/hour per account) bounds page requests.
- The file's times come from the device's clock (`generated_at`) and the server's (`server_generated_at`).
- The manifest's limitations say that pages are read one after another rather than as one snapshot, so changes made during the download may be missing, included or newer, and that a category under partial failures holds only the pages that arrived.

### Removing data from this browser (S20)

Settings › Privacy and data › This browser › Remove. Source: [deviceData.js](../frontend/src/lib/deviceData.js), `RemoveFromBrowser` in [AccountData.jsx](../frontend/src/components/settings/AccountData.jsx).

1. A dialog says what goes (this account's chats, diary entries and drafts, check-ins, Memory Lane and settings in this browser) and what doesn't: the server's data, other browsers and offline devices, downloaded files, and copies at the providers JoySide AI uses.
2. `saathi_account_removed:<id>` is written with the time, then each of the account's keys is removed by name. `localStorage.clear()` is never used, and other accounts' keys and the sidebar state stay.
3. The session is signed out on the server, and the page reloads. The reload drops everything still held in memory: chats on screen, cached group pictures, audio, conflict notices and requests still waiting.
4. If signing out fails, the data is already gone; the dialog says so and offers "Sign out again".

Every account-scoped writer (`writeStored`, saved chats, deletion records, journal, drafts, moods, scrapbook) refuses to write when the marker is newer than the time this tab began using the account. So a tab that was open before the removal can't write anything back, a late reply included, and it reloads as soon as it sees the marker (`storage`, `focus`, `pageshow`, `visibilitychange`). A tab that signs in after the removal starts after the marker and saves as usual. Other browsers and devices can't be reached from here.

## Account deletion

Built on 26 December 2026 on the owner's approval ("Final Account Deletion and Privacy Implementation Approval"), on `feature/settings-privacy-claude`, and merged into `main` as `3e019de` through [pull request #9](https://github.com/NJ018/saathi/pull/9). It covers deleting the server's conversation context (S7, S8), the account fence, account deletion with its ledger, worker and status page (S18, S24), and reconciling a restored backup (S19).

Evidence: **tested** means an automated test covers it (offline, synthetic accounts, Supabase mocked); **PostgreSQL** means the disposable PostgreSQL 18 smoke files cover it; **browser** means it was run in headless Chrome against an offline scratch backend ([verification](#deletion-verification)); **source** means read in the code only. Nothing here was run against a real Supabase project or a real database.

**Release blocker.** Mocked provider tests don't verify production deletion. Until it is verified on production-like infrastructure ([production configuration](#production-configuration)), only synthetic or team test accounts should use a deployment. Telling users that deletion is unavailable isn't enough to admit them.

### Account deletion as built

**In Settings** (Privacy and data › Delete your account, [DeleteAccount.jsx](../frontend/src/components/settings/DeleteAccount.jsx)):
1. `GET /account/deletion` says whether this server can delete accounts. If it can't, the panel says so and offers nothing else.
2. The dialog says what is deleted and what isn't: other browsers, downloaded files, the providers' copies and database backups until they expire.
3. The user types "delete my account" (case and extra spaces ignored), then confirms with a fresh, single-use email code (`delete_account`).
4. Before sending anything, the browser makes the [status token](#following-a-deletion) and keeps it in this tab.
5. On acceptance, this account's browser keys are removed by name, as in [S20](#removing-data-from-this-browser-s20), and the tab opens the status page.
6. If the answer is lost, the tab looks the token up. If it's found, the tab follows the deletion. A 404 means nothing arrived. If the lookup gets no answer either, the tab offers the status page.

**API** ([api/account_deletion.py](../backend/app/api/account_deletion.py)):

| Request | Needs | Answers |
| --- | --- | --- |
| `GET /account/deletion` | Session | `{available, confirmation}` |
| `POST /account/deletion {confirmation, status_token}` | Session, a `delete_account` grant (used up), `RATE_LIMIT_ACCOUNT_DELETION` (5/hour per account) | 202 with the status, and the session cookie removed. 422 `confirmation_required`, 403 `recent_auth_required`, 503 `deletion_unavailable` (nothing changed), 409 `deletion_started` (already started with another token). The same token again gets the status with `replayed: true` |
| `GET /account/deletion/status` with `X-Saathi-Deletion-Token` | No session and no cookie; `RATE_LIMIT_DELETION_STATUS` (120/hour per address) | `{state, step, requested_at, completed_at, available_until}`, times to the minute, `no-store`. 404 for an unknown or expired token |

**Starting** (`account_deletion.start`, tested):
1. The ledger records `intent`, fsynced. If it can't, the request gets 503 and nothing changes.
2. One database transaction, lifted from the fence:
   - on PostgreSQL, the account's advisory lock is taken exclusively, waiting up to 15 s for transactions already running for it;
   - checks that no marker exists yet;
   - uses up the grant;
   - inserts the marker (`pending`, stage `accept`);
   - deletes every session.

   From its commit, nothing can be written for the account and it can't sign in.
3. The ledger records `accepted`. If it can't, the request still succeeds: the worker records it before erasing anything.

**The worker** ([services/account_deletion.py](../backend/app/services/account_deletion.py)):
- An in-process loop runs every `ACCOUNT_DELETION_WORKER_SECONDS` (60), and a new deletion wakes it at once.
- It claims due deletions with a conditional `UPDATE` (`SKIP LOCKED` on PostgreSQL), giving each a claim ID and a lease of `ACCOUNT_DELETION_LEASE_SECONDS` (300).
- Every transaction that records progress renews the lease only while it still matches the claim. Otherwise the transaction rolls back and the worker stops.
- No transaction is open during the Supabase calls.
- A failed stage is released with backoff of `min(30 s × 2^attempts, 6 h)` and a short error code.
- Shutdown hands the claim back without counting an attempt, and restart resumes at the saved stage.

| Stage | Does | If it fails |
| --- | --- | --- |
| `accept` | Writes `accepted` to the ledger if it isn't there | Retried. Nothing is erased until the ledger has it |
| `erase` | Deletes the account's rows table by table, children first, in batches of `ACCOUNT_DELETION_BATCH_ROWS` (500), by the exact account ID | Retried. Every batch is idempotent |
| `checkpoints` | `adelete_thread` for every checkpoint thread starting with `<account>:` (every namespace and pending write), matched exactly with `substr`/`left` | Retried. A batch that doesn't shrink fails the stage |
| `verify` | Counts every table in the plan and the checkpoint store again | Anything left sends it back to `erase` |
| `provider` | Checks that Supabase's user has exactly this account's UUID, then deletes it for good (`should_soft_delete: false`) | Anything unclear is retried, never counted as done |
| `confirm` | Checks that Supabase no longer has the user | Still there: back to `provider` |
| `record` | Writes `completed` to the ledger, then marks the row completed | Not reported complete until both are written |

Accounts that don't come from Supabase (`provider_status` `not_applicable`) skip `provider` and `confirm`.

**What is erased** (`repository.plan`): game moves, participants and matches; group messages, details, members, picture and groups; saved details and memory settings; diary entries and settings; mood check-ins and settings; Relax Together stories and sessions; usage events and the account's daily usage rows (never the all-accounts `*` rows); the conversation registry; sessions; the `users` row. Then the checkpoint store. `coverage()` fails a test if a table is added without joining the plan.

**Kept afterwards:**
- The marker: account and deletion IDs, stage, attempts, error code, provider status, token hash and times.
- The ledger lines: IDs, times and the token hash.

Both are kept for `ACCOUNT_DELETION_BACKUP_DAYS` plus `ACCOUNT_DELETION_MARGIN_DAYS`, then pruned, database first. Also kept: the all-accounts usage totals and pseudonymous log lines. Outside JoySide AI: database backups until they expire, Supabase's and Groq's own retention, downloaded files and other browsers' copies.

**Schemas** (final, [0010](../backend/app/db/migrations/versions/0010_conversation_threads.py), [0011](../backend/app/db/migrations/versions/0011_account_deletions.py)):

| Table | Columns | Constraints and indexes |
| --- | --- | --- |
| `conversation_threads` | `thread_key` varchar(320) PK, `user_id` varchar(80), `history_key` varchar(32), `generation` int default 1, `deleted_generation` int default 0, `purged_generation` int default 0, `created_at`, `updated_at` timestamptz | `generation >= 1`, `0 <= purged_generation <= deleted_generation <= generation`; `ix_conversation_threads_user_id`; partial `ix_conversation_threads_unpurged (updated_at) WHERE purged_generation < deleted_generation` |
| `account_deletions` | `user_id` varchar(80) PK, `deletion_id` varchar(36), `status` varchar(16) default `pending`, `stage` varchar(16) default `accept`, `attempts` int default 0, `last_error` varchar(48), `provider_status` varchar(16) default `pending`, `status_token_hash` varchar(64), `requested_at`, `next_run_at`, `updated_at`, `completed_at`, `claim_id` varchar(36), `claimed_until` | status in (`pending`, `completed`, `quarantined`); stage in the eight stages; provider status in (`pending`, `deleted`, `absent`, `not_applicable`); `completed_at` set exactly when completed; `attempts >= 0`; unique `deletion_id` and `status_token_hash`; partial `ix_account_deletions_due (next_run_at) WHERE status = 'pending'` and `ix_account_deletions_completed (completed_at) WHERE status = 'completed'` |

Both upgrades are idempotent on SQLite and stop on a half-made table. Downgrading `0011` is refused while any record exists, and `0010` while context waits to be purged or a conversation was restarted. Tested on SQLite and PostgreSQL: fresh installs, an upgrade from a synthetic `0009` database keeping its rows, recovery, refusals and no drift against the models.

**Amendments to the approved schemas, and why:**

| Change | Why |
| --- | --- |
| `account_deletions.deletion_id`, unique | Ties the marker to its ledger events, so the worker and reconciliation can tell one deletion of an account from another and settle the right intent |
| Status `quarantined` | Reconciliation fences an account whose deletion it can't prove either way, as the approval asks, without deleting anything |
| `status_token_hash` unique | One record per token, so a status lookup can never answer with another account's deletion |
| Check constraints on states, stages, attempts, completion and generations | A bug can't write an impossible state |
| Partial indexes instead of the proposed `(status, next_run_at)`, `(completed_at)` and `(deleted_generation, purged_generation)` | Only the rows the worker scans are indexed |
| Retention from `ACCOUNT_DELETION_BACKUP_DAYS` plus `ACCOUNT_DELETION_MARGIN_DAYS` (14), not a fixed 60 days | The approval rejects an assumed horizon. The default 0 keeps deletion unavailable |
| No `ACCOUNT_DELETION_PROVIDER=skip` | The approval asks for no configuration bypass. Tests replace the module variable `account_deletion.provider` |
| Backoff `min(30 s × 2^n, 6 h)` | Bounded, and never gives up. The proposed `account_deletion_stuck` log after 10 attempts wasn't built; each retry logs `account_deletion_retry` with its attempt count |

### Conversation generations

Source: [services/conversations.py](../backend/app/services/conversations.py), [api/conversations.py](../backend/app/api/conversations.py), [fenced_saver.py](../backend/app/graph/fenced_saver.py), [ServerContext.jsx](../frontend/src/components/settings/ServerContext.jsx).

**Thread IDs.**
- Each remembered conversation has a row in `conversation_threads`, keyed by the thread ID it always had: `<account>:<history key>[:<conversation>]`. That is generation 1's checkpoint ID, so existing conversations are unchanged.
- Generation g ≥ 2 uses `<account>:~<g>:<history key>[:<conversation>]`. Only a registered history key may follow the account in a generation-1 ID, so no client-chosen conversation ID can make a `~` ID.

**Turns.**
- `POST /chat` and `/chat/voice` send `context_generation` (none means 1, as older clients send). Answers carry the live generation, which the browser keeps on the chat (`contextGeneration`).
- Before anything stored is read or transcribed, the server refuses:
  - a deleted conversation with 409 `conversation_deleted`;
  - another generation with 409 `conversation_outdated` and the live `context_generation`.
- A replayed answer is returned only if the conversation is still live afterwards.
- Saved details from a turn are written only while its generation is live, in the same transaction.
- The browser offers **Start fresh** for a deleted chat and **Retry** for an outdated one. Remembered chats send no history, so an old tab can't repopulate deleted context.

**Starting again.** Only `POST /chat/conversations/restart`, which the browser calls when the user chooses Start fresh, opens generation `deleted_generation + 1`. It answers 409 `conversation_active` if the conversation wasn't deleted.

**Deleting** (Settings › History and memory › Conversation context on JoySide AI's server):
- `GET /chat/conversations` counts live conversations by companion, with no text.
- `POST /chat/conversations/delete` takes `{scope: conversation|companion|all, persona, conversation_id, confirm}`; `all` needs `confirm: "delete-all"`.
- It needs a recent email-code confirmation for `conversations` on this session, as the owner's Phase A approval requires. The confirmation is reusable for its ten minutes, so several companions can be deleted in turn. The check commits before refusing, so an account being deleted gets 410 from the fence rather than a request for a code.
- Deleting:
  1. registers any checkpoint threads the registry doesn't know yet;
  2. sets `deleted_generation = generation` in one transaction, which waits for a checkpoint write in progress;
  3. purges each deleted generation with `adelete_thread`;
  4. counts the store's tables before setting `purged_generation`.
- Anything left is retried by the worker.
- Chats saved in the browser and saved details (Memory Lane) are separate.

**Checkpoint writes.**
- `aput` and `aput_writes` run inside a fenced transaction that locks the conversation's row for its live, undeleted generation. The account's marker is checked too: by the fence on PostgreSQL, explicitly on SQLite.
- The transaction stays open until the saver has written. Writes for another account, a lifted context, a deleted generation or a deleted account are refused.
- Synchronous writes and copying a thread are refused outright.

**Existing threads.** At startup, `adopt` registers threads from before `0010` by exact parsing, each account under its own fence. It only inserts, skips accounts being deleted and counts what doesn't parse. The export shows only each conversation's live generation.

### Account fence

Source: [app/db/fence.py](../backend/app/db/fence.py). A context variable holds the fence state, and asyncio tasks inherit it:

| State | Set by | May write |
| --- | --- | --- |
| `Scope(account)` | `current_account`, sign-in, adoption and purging (per account) | Only in transactions fenced for that account |
| `LIFTED` | Startup routines, migrations, the deletion worker, `python -m app.accounts` | Anything |
| `STRICT` | Every request until it's signed in; the process default | Nothing |

- **PostgreSQL.** A fenced transaction's first statements take `pg_advisory_xact_lock_shared` on the account (5 s `lock_timeout`; 503 `account_busy` if it runs out), then look for a marker (410 `account_deleted`). Starting a deletion takes the same lock exclusively, so it waits for every transaction already running for the account, and every later one sees the marker. Advisory locks live in the database server, so this holds across processes and hosts.
- **SQLite** (development). Just before commit, after flushing, the transaction looks for the marker. A transaction that wrote holds SQLite's only write lock by then, so a deletion committed either before it or after it.
- **Guard.** An engine-level hook refuses any `INSERT`, `UPDATE` or `DELETE` on an application table outside a fenced transaction (`UnfencedWrite`), before it reaches the database: ORM, Core, raw SQL, bulk statements and direct connections alike.
- **Detectors.** Per request, they flag a transaction left open across a provider call and a second fenced transaction opened by a task whose first is still open. Production logs them (`POLICY = "log"`); tests raise.

**Write-path coverage:**

| Path | How it is fenced | Evidence |
| --- | --- | --- |
| Chat turns, usage events, saved details after a turn | Request scope; details only while the generation is live | Tested; PostgreSQL |
| Checkpoints | Fenced saver (above) | Tested; PostgreSQL |
| Saved details (Memory Lane), profile, diary, moods, Relax Together, groups, games | Request scope | Tested: every route refused once a deletion lands after sign-in |
| Game companion turns and group replies in their own tasks | The task inherits the scope | Tested |
| Sign-in | `fence.account(id)` around the session insert: 403 `account_deleted` | Tested |
| Usage reservations and totals | Request scope. For an account being deleted, a reservation is still given back in the all-accounts total, lifted | Tested: totals exact with a reservation in flight |
| Startup pruning (usage, Relax, diary and mood markers) | Lifted; only removes or updates expired rows | Source |
| Adoption of existing threads | Each account's own scope; accounts being deleted are skipped | Tested |
| Purging deleted conversations | The worker reads lifted and records each purge under its account's scope | Tested |
| Migrations, `python -m app.accounts` | Lifted, with the backend stopped | Source |
| Raw SQL, bulk statements, direct connections | The guard | Tested: every application table guarded |

**Lock ordering** (PostgreSQL smoke, PostgreSQL 18.6):
- A running fenced transaction holds off the deletion, and every later one is refused.
- Lock waits are bounded both ways.
- A nested fenced transaction queued behind a waiting deletion fails with `account_busy` within the lock timeout. That is a cycle PostgreSQL's deadlock detector can't see, because one side is a client-side wait.
- With the pool used up, waits end at `pool_timeout`.
- Twelve fenced checkpoint writes at once on a pool of two all finish.

This is evidence for the orderings tested, not proof that deadlocks are impossible. Ordinary request code opens one transaction at a time, and no transaction is open during a provider call (both detected).

### Deletion ledger

Source: [services/deletion_ledger.py](../backend/app/services/deletion_ledger.py) and [services/ledger_guard.py](../backend/app/services/ledger_guard.py). A database restored from a backup forgets every deletion made after that backup, so the ledger keeps them outside the database's restore boundary. Since `73d552f` (the production deployment foundation), the ledger is format v2 and the backend refuses to start or serve without it. The full design, its checks and the operator commands are in [DEPLOYMENT.md](DEPLOYMENT.md#the-deletion-ledger); in brief:

- **Format v2.** A header line names the ledger (a UUID) and the deployment. Each event line carries its sequence number and the SHA-256 of the line before it (a hash chain), plus a checksum. The event data is `{event, deletion, account, at, status}`, where `status` is the token's SHA-256. It never holds an email, a message or anything the account wrote. A marker file beside it names the same ledger.
- **Events.** `intent` (before the database transaction; proves nothing alone), `accepted`, `aborted` and `completed`. A deletion's state is its strongest event: completed, then accepted, then aborted, then intent. Compaction restates kept deletions as `carry` events.
- **Binding and watermark.** `python -m app.accounts ledger init` creates the ledger and binds the database to it (migration `0012`, table `deployment_ledger`). The database records the last ledger line it has seen. The watermark moves forward only, by compare-and-set, after each durable append.
- **Durability.** Each append is one `write` followed by `fsync`, serialised with `flock` on `<path>.lock`, and never creates the file. A torn last line after the watermark was never recorded, and is cut off before the next append. A damaged line at or before the watermark stops the backend.
- **Protection.** A deployment is protected when it is bound, runs as `staging` or `production`, or has any deletion record. A protected backend refuses to start, and stops serving private requests (503) once running, if the ledger is missing, unmounted, unreadable, corrupt, an older copy or another deployment's, or the database was restored. Changing settings doesn't lift this.
- **Compaction.** It drops completed and aborted deletions older than the retention period, after their markers are pruned. It never cuts past the database's watermark (whose line can become the new anchor). It keeps every remaining line byte for byte, so the chain stays verifiable, and replaces the file atomically. A crash or a full disk leaves the ledger as it was.
- **Where it lives.** In the containers, an external Docker volume mounted at `/var/lib/saathi/ledger` on the one host that runs the backend. It is outside the database's backup and restore boundary, and must be backed up independently, encrypted, off the host ([DEPLOYMENT.md](DEPLOYMENT.md#backups-and-restore)).

### Failure matrix

Every ordering of database and ledger failure, and the worker's and provider's. All rows are tested offline unless marked.

| When | What fails | Result |
| --- | --- | --- |
| Before the transaction | The ledger can't record `intent` | 503 `deletion_unavailable`. The database is untouched |
| In the transaction | Lock timeout, grant missing, or a database error | Rolled back, and the intent closed `aborted`. If the ledger is down then, the process remembers it and the worker closes it when the ledger is back. After a restart it stays open (below) |
| In the transaction | A concurrent request got there first | The intent is closed. The same token gets the existing status; another gets 409 `deletion_started` |
| At commit | The commit raises, so its outcome is unknown | The marker decides; on PostgreSQL the check waits on the exclusive lock first. Marker with this deletion's ID: accepted, and the request succeeds. No marker: intent closed, error returned. The check fails too: the intent stays open |
| After commit | The ledger can't record `accepted` | 202 anyway; the fence holds. The worker writes `accepted` before erasing anything (`accept`, and each tick's ledger sync) |
| After commit | The response never reaches the browser | The browser looks its token up. The deletion is followed either way (tested, and in the browser) |
| Any time | An intent with no marker and no abort | Never closed by its age. Closed when a later deletion of the account was accepted; otherwise counted in the logs, quarantined by reconciliation or released by an operator |
| Worker | The lease ran out, or another worker took over | The renewal fails, the transaction rolls back, and nothing is recorded |
| Worker | The backend restarts between stages | Resumes at the saved stage once the lease ends. Shutdown hands the claim back |
| `erase`, `checkpoints` | A database or store error | The batch rolls back and is retried with backoff |
| `verify` | Rows or checkpoints reappeared | Back to `erase` |
| `provider`, `confirm` | Timeout, network error, 401, 403, 429, 5xx, a 404 that isn't `user_not_found`, an unreadable body or another user's ID | Retried with backoff, never counted as done |
| `confirm` | The user is still there after a delete | Back to `provider` |
| `accept`, `record` | The ledger is unavailable | Retried. Nothing is erased before `accepted`, and nothing is reported complete before `completed` |
| Any time | The ledger is corrupt (a damaged line, or one the database recorded is missing) | CRITICAL. The backend stops serving every request but health checks (503), the worker stops, and nothing is erased, until an operator repairs it and restarts ([DEPLOYMENT.md](DEPLOYMENT.md#while-serving)) |
| Startup | The database was restored and has forgotten deletions the ledger has | The backend refuses to start until [reconciled](#restoring-a-backup) |
| Startup | The ledger is missing, unreadable, corrupt, unmounted, an older copy or another deployment's | The backend refuses to start, with a reason code (fixed in `73d552f`: audit findings C1 and C2; tested offline and in the container) |
| Reconcile | The ledger lost a deletion the database has (an older copy put back) | Recorded again, and run from `accept`. Other copies can be merged with `--ledger` |
| — | The database and the ledger both lost a deletion | Not recoverable by JoySide AI. This is why the ledger needs its own backups |

### Following a deletion

Source: [lib/accountDeletion.js](../frontend/src/lib/accountDeletion.js), [deletion/DeletionStatus.jsx](../frontend/src/deletion/DeletionStatus.jsx), [deletion-status.html](../frontend/deletion-status.html). Tested and browser-checked.

- **The token.** 32 bytes from `crypto.getRandomValues`, base64url (43 characters). It's made before the request and kept only in this tab's `sessionStorage` (`saathi_deletion_status`), never in `localStorage` or a cookie. The server keeps its SHA-256 only, unique per record.
- **Looking it up.** The token goes in the `X-Saathi-Deletion-Token` header. The lookup sends no cookie and no account header, and it works without a session, because the account can't sign in any more. Responses are `no-store` and limited per address. Request logs hold the method, route and status only, so the token is never logged.
- **The answer** is minimal: `in_progress` or `completed`; a step (`received`, `erasing`, `signing_in`, `finishing`, `completed`); and times rounded to the minute. A quarantined deletion shows as in progress.
- **Expiry.** While pending, the token works until the deletion completes. After that it works until `available_until`, which is the completion plus the backup horizon plus the margin. Then the marker is pruned and the lookup answers 404.
- **The status link.** It is `deletion-status.html#token=…`. Browsers never send a fragment to a server. The page moves the token into this tab's storage and replaces the history entry without it at once; any fragment is removed.
- **The page.** It is its own Vite entry with its own CSS and system fonts, and loads no third-party resources. It sets `referrer: no-referrer` and `robots: noindex`. While in progress, it checks every 60 seconds when visible, and "Forget this status in this tab" clears the token.
- **Signed out.** A signed-out tab that still holds a token shows "An account deletion was asked for in this tab" with a link to the page.
- **Deployment.** It must be served as a static file from the app's origin.

### Restoring a backup

Restoring the database brings back the rows, sessions and (on PostgreSQL) checkpoints that deletions removed. Source: [deletion_reconcile.py](../backend/app/services/deletion_reconcile.py), [accounts.py](../backend/app/accounts.py). Tested with synthetic ledgers on SQLite copies (`test_deletion_reconcile.py`) and a PostgreSQL dump and restore (`smoke_postgres_deletion.py`).

1. Stop the backend on every host, and keep public traffic away.
2. Copy the ledger and any independent copies of it aside before changing anything.
3. Restore the database. In development, restore the SQLite checkpoint file too; on PostgreSQL the checkpoints are in the database.
4. Run `python -m app.accounts status` from `backend/` with the backend's environment. It prints counts only, including "missing from the database".
5. Run `python -m app.accounts reconcile --backend-stopped [--ledger COPY ...]`. It:
   - merges the copies into the ledger;
   - revokes every session;
   - sets every deletion the ledger shows as accepted, or completed within retention, to run again from `erase`;
   - quarantines each intent it can't settle (the account is fenced, nothing deleted);
   - records in the ledger any deletion only the database knows, and runs it from `accept`;
   - runs every deletion to the end here, Supabase included;
   - checks each one: no rows, no checkpoints, identity gone.
6. Read the exit code:
   - 0: every deletion is verified.
   - 2: some accounts are quarantined (fenced; settle them).
   - 3: a deletion is incomplete. Don't reopen; run reconcile again.
   - 1: an error, such as an unusable ledger, or `--backend-stopped` missing.
7. Settle quarantined accounts: `python -m app.accounts quarantined`, then `confirm DELETION_ID` (the deletion goes ahead) or `release DELETION_ID` (unfenced, and the intent closed in the ledger). Release only once you've made sure the account wasn't deleted. `release` also closes an intent left open outside a restore.
8. Start the backend. It refuses to start while the ledger still has deletions the database doesn't (`database_behind_ledger`). `reconcile` also moves the database's ledger watermark forward ([DEPLOYMENT.md](DEPLOYMENT.md#backups-and-restore)).

Manual requirements that remain:
- Reconciling needs the Supabase key, because a Supabase restore brings identities back.
- Every user signs in again after a restore.
- Per-item deletions made after the backup aren't reapplied: single conversations, saved chats, saved details, diary entries and the like. Only account deletions are.
- The ledger's own backups must be tested along with the database's.

### Production configuration

Deletion is unavailable, and Settings says so, unless all of these hold. The reasons are logged at startup and on each worker pass with pending work (`account_deletion_unavailable`). No setting skips the identity stage.

| Setting | Default | Needed |
| --- | --- | --- |
| `SUPABASE_URL`, `SUPABASE_SECRET_KEY` | empty | An HTTPS URL and the project's secret key. Backend only: never in a `VITE_` variable, the bundle, logs, exports or CI. Sent on `apikey` and `Authorization: Bearer` to `GET` and `DELETE /auth/v1/admin/users/{uuid}`, with no redirects and the Supabase timeout |
| `ACCOUNT_DELETION_LEDGER_PATH` | empty (the production image sets `/var/lib/saathi/ledger/deletions.log`) | An absolute path on a persistent volume outside the database's restore boundary. The folder must be owned by the backend's user and writable by nobody else. Initialised once with `ledger init`, and bound to the database. Back it up independently |
| `ACCOUNT_DELETION_BACKUP_DAYS` | 0 (unavailable) | The verified backup and point-in-time recovery horizon of the deployment's database |
| `ACCOUNT_DELETION_MARGIN_DAYS` | 14 | Added to the horizon for how long markers and ledger entries are kept |
| `ACCOUNT_DELETION_WORKER_ENABLED`, `_WORKER_SECONDS`, `_LEASE_SECONDS`, `_BATCH_ROWS`, `_INTENT_MINUTES` | true, 60, 300, 500, 30 | Keep the lease well above twice `SUPABASE_TIMEOUT_SECONDS` |
| `RATE_LIMIT_ACCOUNT_DELETION`, `RATE_LIMIT_DELETION_STATUS` | 5/hour, 120/hour | Per-address limits need Uvicorn's `--proxy-headers` behind a proxy |

None of these has been done, and each needs the owner:
- Choose the ledger storage. No paid service without approval.
- Confirm the Supabase backup and point-in-time recovery horizon.
- Configure the secret key.
- With separate approval, try the admin API against a non-production Supabase project. Its request format has never been tried live.
- Run one deletion end to end on staging, and a restore with `reconcile`.
- Run the backend on one host for the ledger.
- Serve `deletion-status.html` from the app's origin.
- Apply `0009`–`0011`, which needs approval.

### Deletion verification

On 26 December 2026, in the worktree, with the shipped defaults unless stated. Every account and value was synthetic, and no live Groq, ElevenLabs or Supabase request was made.

| Check | Result |
| --- | --- |
| Backend, full, `-W error` | 3,793 passed (3,663 at the checkpoint) |
| Offline evaluation files (11) | 383 passed |
| `test_egress.py` (offline network protection) | 28 passed |
| PostgreSQL smoke, 7 files on a disposable PostgreSQL 18.6 cluster | 67 passed in each of 3 runs |
| Frontend `npm test` | 576 passed (561 at the checkpoint) |
| Frontend `npm run build` | Passed: JavaScript 1,030.45 kB in all (292.69 kB gzipped), with the usual chunk-size warning. The status page loads its own 3.99 kB script and 1.90 kB of CSS, and the 231.90 kB chunk it shares with the app (React and the API client), with no third-party URL |
| Browser, dev server (StrictMode) and `vite preview` | 34 of 34 checks passed under each. Headless Chrome with its own profile, separate contexts for two accounts, a second device of one of them and a device with only the status link, against this worktree's backend offline on a scratch SQLite database, with a scripted model and stand-ins for Supabase's code and admin endpoints |
| Layout, `vite preview` | The two new panels and their dialogs at 1440, 1024, 768, 390 and 320 px, light and dark: no sideways scrolling, dialogs fit, no script errors |
| CI on GitHub | [run 51974005727](https://github.com/NJ018/saathi/actions/runs/51974005727) at `38d44a6` (this work's commit) passed all three jobs: Backend Tests 3,793, Frontend Tests and Build 576 and the build, Chess Engine 19. The checkpoint `86ed02b` passed in [run 51930061812](https://github.com/NJ018/saathi/actions/runs/51930061812). After the merge, [run 51977950207](https://github.com/NJ018/saathi/actions/runs/51977950207) on `main` at `3e019de` passed all three jobs |

The browser checks covered:
- deleting one companion's context after a wrong and then a right email code;
- Start fresh into generation 2, and an older copy of the chat on another device refused, then carrying on in generation 2 without sending its history;
- the typed phrase;
- account deletion followed to the end on the status page, whose requests went only to JoySide AI's origins: the token in its header, no cookie, no referrer, `no-store`;
- the status link on a device with no session, its fragment removed;
- the signed-out notice;
- the other session refused at once, and signing in again as the same identity refused;
- the deleted account with no rows in any table, by a raw scan and by the erase plan, no orphaned child rows and no checkpoints;
- the other account intact and still chatting;
- the marker completed, the ledger with intent, accepted and completed, mode 0600 and no email.

### Deletion limitations

- **Restores.** A restore brings back per-item deletions made after the backup; only account deletions are reconciled. Restoring the database and the ledger together to an older consistent state can't be detected; independent ledger backups are the mitigation.
- **Timing.** Recent-answer caches in other processes expire on their own within about 2 minutes. Clocks are assumed to be in sync for leases and grants.
- **Status lookups.** After a lost response, a 404 from the status lookup is true only when it was made.
- **Thread IDs.** They rely on account IDs being `supabase:<uuid>`, so `<other account>:<x>` can't collide. Adoption scans every thread at startup.
- **Counting.** The context summary counts registered conversations, including ones without checkpoints.
- **Scope.** Deleting reaches only this browser's copy of local data. Other browsers keep theirs, and can't sign in to remove it afterwards.
- **Startup cleanup.** Every start still deletes `usage_events` older than 90 days (irreversible; from the checkpoint commit).

## Deployment readiness

| Need | State | Notes |
| --- | --- | --- |
| Supabase admin key (`SUPABASE_SECRET_KEY`) | Not configured | Needed for account deletion ([production configuration](#production-configuration)). Backend-only: never in `VITE_` variables, logs, CI or exports. The admin API has never been called live |
| Deletion ledger (`ACCOUNT_DELETION_LEDGER_PATH`) | Designed, not provisioned | In the containers: an external volume on the backend's host, initialised with `ledger init` ([DEPLOYMENT.md](DEPLOYMENT.md#first-deployment)). Its independent, encrypted, off-host backups aren't set up. No paid service without the owner's approval |
| Backup horizon (`ACCOUNT_DELETION_BACKUP_DAYS`) | Not confirmed | Default 0 keeps deletion unavailable. Ledger retention is the horizon plus `ACCOUNT_DELETION_MARGIN_DAYS` (14) |
| Migrations `0010`, `0011` on the real database | Not applied | On `main` since `3e019de`. So far applied only to disposable SQLite and PostgreSQL databases; the next backend start applies them to the database it's given, so back it up first |
| Custom SMTP for Supabase Auth | Owner to set up | Supabase's built-in sender allows 2 emails an hour, shared by sign-in and confirmation codes |
| Email templates with `{{ .Token }}` | Owner to check | Sign-in and confirmation use codes, not links |
| Groq retention / zero data retention | Owner to check | Replies are generated by Groq; their retention isn't JoySide AI's |
| Privacy policy and terms | Missing | Help and the docs avoid legal claims |
| Support contact | Missing | No contact or feedback channel is shown anywhere; deletion requests need one |
| Backups and restore | Not verified | The Supabase backup horizon hasn't been checked; restoring brings deleted rows back until [reconciled](#restoring-a-backup) |
| Migration `0009` on the real database | Not applied | Applied only to disposable SQLite and PostgreSQL databases. It runs at startup (or `python -m app.db.migrate`) |
| Startup cleanup (irreversible) | Runs at every start | Deletes `usage_events` older than `USAGE_RETENTION_DAYS` (90) and clears their `crisis` flags. Back up first if those rows are wanted |
| Speech settings | Unchanged | `TTS_ENABLED=false`, `VOICE_LOUNGE_ENABLED=false`, `VITE_VOICE_LOUNGE_ENABLED=false`; voice notes still work |

## Implementation manifest

**Owner's decisions (26 Dec 2026, "Phase A Review and Implementation Approval"):**

- Approved: S1, S2 (with deletion generations and markers), S3, S4, S5 (atomic expected-profile check), S6, S10, S11, S12, S15, S16, S17, S20, S22.
- Approved in objective, subject to a revised design: S7, S8, S18, S19, S23, S24. The fixed 600-second drain is rejected as the main protection. Real write fencing is required at every application write and every checkpoint write.
- Recent authentication is required for: server and combined export, account deletion, server conversation deletion, account-wide server deletion, revoking other sessions, and signing out everywhere.
- Deferred: S9a, S9b (the 365-day target is approved in principle), S13, S14 (with no `0010_email_changes` migration), S21.
- Migrations: `0009_auth_session_details` approved in principle. The thread and deletion migrations wait for the [revised design](#revised-deletion-and-fencing-design) to be accepted.
- Priority: early-access readiness tonight, without trading off correctness or security. If secure deletion can't be finished safely, keep it unavailable and recommend a private staging launch.

| Phase | Status | Notes |
| --- | --- | --- |
| A, audit and proposal | Done 26 Dec 2026, approved with amendments | Baseline: backend 3,630, frontend 530, build 987.90 kB. |
| B, cross-tab, privacy copy, profile, motion | Done 26 Dec 2026 | S1–S6, S10 |
| C, recent confirmation and sessions | Done 26 Dec 2026 | S11, S12; migration `0009` |
| D, downloads | Done 26 Dec 2026 | S15–S17 |
| E, this browser and Help | Done 26 Dec 2026 | S20, S22 |
| F–G, deletion | Done 26 Dec 2026, on `main` since `3e019de` | Design and `0010`/`0011` approved. Tested offline, on disposable PostgreSQL and in the browser ([account deletion](#account-deletion)). Release blocker until verified on production-like infrastructure. |
| H, verification | Done 26 Dec 2026 for B–E, and for F–G ([deletion verification](#deletion-verification)) | Backend 3,663 with `-W error`; offline evaluations 383; PostgreSQL smoke 56 × 5 runs; frontend 561; build 1,012.50 kB; browser check under the development server and `vite preview`. Chess Engine needs CI (no Stockfish here). |

Mandatory tests from the approval, and where they are:

| Test | Where | State |
| --- | --- | --- |
| Simultaneous single-use grant consumption | `test_account_sessions.py`, `smoke_postgres_settings.py` | Tested (SQLite, PostgreSQL) |
| Revoked session usage | `test_account_sessions.py`; browser check | Tested |
| Cross-account export | `test_account_export.py`, `accountExport.test.js`, `smoke_postgres_settings.py`; browser check | Tested |
| Stale-tab consent restoration | `interactions.test.js`, `chatStore.test.js` | Tested |
| Deleted conversation resurrection | `interactions.test.js`, `chatStore.test.js`, `deviceData.test.js` | Tested |
| Partial export failure | `accountExport.test.js`, `interactions.test.js` | Tested |
| Other-account preservation | `deviceData.test.js`, `interactions.test.js`; browser check | Tested |
| Deletion during active chat, delayed checkpoint writes, stale generations, concurrent profile, journal and mood writes, pending game and group operations, concurrent deletion requests, worker lease expiry and stale completion, restart between stages, database and ledger failures, provider timeout and retry, backup restoration, near-prefix IDs | `test_account_deletion.py`, `test_fence.py`, `test_conversation_context.py`, `test_deletion_ledger.py`, `test_deletion_reconcile.py`, `test_deletion_migrations.py`, `smoke_postgres_deletion.py`, frontend `interactions.test.js` and `accountDeletion.test.js`; browser check | Tested offline, on PostgreSQL and in the browser |

Committed as a checkpoint on `feature/settings-privacy-claude` and opened as a draft pull request into `main` on the owner's approval (26 Dec). The deletion work followed on the same pull request, as the final approval authorized. On the owner's request, [pull request #9](https://github.com/NJ018/saathi/pull/9) was marked ready and merged into `main` as `3e019de` on 26 December, after CI passed ([run 51977950207](https://github.com/NJ018/saathi/actions/runs/51977950207) on `main`).

Native-speaker review needed after Phase B: Settings labels and captions, reminder texts, and Home's greetings and reflections (already pending).
