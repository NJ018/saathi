# Database and storage

The schema below comes from the [SQLAlchemy models](../backend/app/db/models.py), [startup schema code](../backend/app/db/session.py), and the [temporary SQLite test fixtures](../backend/tests/conftest.py). The audit did not inspect live database contents. Deployment-specific schema state remains unverified.

## Application database

| Table | Columns and constraints in source |
| --- | --- |
| `users` | `id` string PK, `name` string, `is_adult` boolean, `created_at` UTC timestamp. Nullable `age` integer and `gender`, `preferred_language`, `hindi_address` varchar(16). Profile writes derive `is_adult` from age. Partner authorization reads `age`. |
| `auth_sessions` | `token_hash` varchar(64) PK, `user_id` varchar(80), `email` varchar(254), indexed `expires_at` timestamp. Only the session token hash is stored. |
| `usage_events` | Auto-increment integer `id` PK, indexed string `user_id`, string `persona`, integer `message_chars`, boolean `crisis`, UTC `created_at`. Completed turns write usage metadata even in temporary chats. |
| `saved_memories` | String UUID `id` PK, indexed string `user_id`, indexed string `persona`, string `kind`, `content` varchar(200), `is_shared` boolean default false, UTC `created_at`, indexed `expires_at`. |

Ownership is a logical relationship through the verified `supabase:<uuid>` account ID. Sessions can exist before a profile is created. These models have no database foreign keys or cascades. Usage and saved details store the canonical persona history key, which may be a legacy category key.

## Conversation checkpoints

- With SQLite, the application uses `DATABASE_URL` for the app tables and `CHECKPOINT_PATH` for a separate LangGraph SQLite saver. Defaults are `saathi.db` and `checkpoints.db`, relative to the backend process directory.
- With PostgreSQL, the app uses the configured PostgreSQL database for app and checkpoint tables, and `CHECKPOINT_PATH` is unused. LangGraph owns checkpoint table definitions and setup. Its SQLite saver uses `checkpoints` and `writes`. The PostgreSQL saver uses `checkpoint_migrations`, `checkpoints`, `checkpoint_blobs`, and `checkpoint_writes`.
- Thread identity is `account-id:history-key[:conversation-id]`. The client supplies the optional conversation ID. Preserve the legacy key mappings in [architecture](ARCHITECTURE.md).
- Checkpointing can persist messages and inferred turn metadata. A bounded current message list and prompt budget limit recent context. Older snapshots can remain. The app has no checkpoint purge or export endpoint, and browser chat clearing leaves previously written server records in place.

## Saved detail lifecycle

- Capture and retrieval require both `remember` and `save_details`. The second setting is off by default. Saved details start private to the companion that saved them.
- The app considers up to two candidates per turn. Only source-text quotes of 4–200 characters in the preference, goal, or event categories can be saved. Local filters and case-insensitive deduplication reduce inappropriate or repeated capture. Filter coverage is limited. Crisis turns skip capture.
- Defaults are 20 details per companion, 90-day expiration, and up to four eligible details in turn context. API listing and consented retrieval lazily remove expired details for the account. Retrieval ranks recent candidates by word overlap.
- Sharing exposes the item to other companions for future consented turns within the same account. Making it private or deleting it changes future detail retrieval. Earlier conversation messages and checkpoints have a separate lifecycle. [Memory implementation](../backend/app/db/memory.py)

## Browser storage

| Key | Content |
| --- | --- |
| `saathi_preferences:<account-id>` | Partner choice, theme, chat history/consent toggles, voice replies and playback preferences, and relaxation motion setting. |
| `saathi_chats:<account-id>` | Visible thread IDs, messages, timestamps, unread state, and any returned reply audio stored with messages. Temporary chats stay in memory. |
| `saathi_diary:<account-id>` | Journal content, dates, moods, categories, and tags as local browser data. |
| `saathi_daily_mood:<account-id>` | Latest Home mood check-in and its local calendar date. |
| `saathi_name:<account-id>` | Legacy preferred-name fallback for onboarding. |
| `saathi_navigation_collapsed` | Sidebar collapsed state shared by accounts on the browser. |

Browser storage is scoped by origin and, for user records, the account key. Sign-out leaves these keys in place. The app does not add its own encryption or cross-device sync to browser storage. The browser keeps sent user recordings in memory for playback during the current visit. Transcribed messages and companion audio can be saved with normal history. The anonymous prototype’s unsuffixed keys are not imported into signed-in accounts.

## Upgrades and operational boundaries

Startup creates missing tables and adds the four user profile fields and the saved-detail sharing flag when absent. It renames `usuage_events` if `usage_events` does not already exist. Existing rows are left in place and duplicate old/new tables are not merged. There is no application migration ledger and switching database backends does not transfer data. Review and obtain approval before schema changes. Back up the app database and checkpoint store together before approved upgrades. See the [backend setup](../backend/README.md#upgrade-existing-data).
