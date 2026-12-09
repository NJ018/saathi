# Database and storage

The schema below comes from the [SQLAlchemy models](../backend/app/db/models.py), the [Alembic revisions](../backend/app/db/migrations/versions/), and the [temporary SQLite test fixtures](../backend/tests/conftest.py). The audit did not inspect live database contents. Deployment-specific schema state remains unverified.

## Application database

| Table | Columns and constraints in source |
| --- | --- |
| `users` | `id` string PK, `name` string, `is_adult` boolean, `created_at` UTC timestamp. Nullable `age` integer and `gender`, `preferred_language`, `hindi_address` varchar(16). Profile writes derive `is_adult` from age. Partner authorization reads `age`. |
| `auth_sessions` | `token_hash` varchar(64) PK, `user_id` varchar(80), `email` varchar(254), indexed `expires_at` timestamp. Only the session token hash is stored. |
| `usage_events` | Auto-increment integer `id` PK, indexed string `user_id`, string `persona`, integer `message_chars`, boolean `crisis`, UTC `created_at`. Completed turns write usage metadata even in temporary chats. |
| `saved_memories` | String UUID `id` PK, indexed string `user_id`, indexed string `persona`, string `kind`, `content` varchar(200), `is_shared` boolean default false, UTC `created_at`, indexed `expires_at`. |
| `provider_usage_daily` | Integer `id` PK, `user_id` varchar(80), `usage_date` date (UTC), `provider` varchar(32), `metric` varchar(48), bigint `quantity` default 0, `updated_at`. Unique `(user_id, usage_date, provider, metric)`; index `(usage_date, provider, metric)`. `user_id` `*` holds the all-accounts total. Counts only, never content. Rows older than `USAGE_RETENTION_DAYS` (90) are deleted at startup. |
| `alembic_version` | Alembic's current revision. |

Ownership is a logical relationship through the verified `supabase:<uuid>` account ID. Sessions can exist before a profile is created. These models have no database foreign keys or cascades. Usage and saved details store the canonical persona history key, which may be a legacy category key.

## Conversation checkpoints

- With SQLite, the application uses `DATABASE_URL` for the app tables and `CHECKPOINT_PATH` for a separate LangGraph SQLite saver. Defaults are `saathi.db` and `checkpoints.db`, relative to the backend process directory.
- With PostgreSQL, the app uses the configured PostgreSQL database for app and checkpoint tables, and `CHECKPOINT_PATH` is unused. LangGraph owns checkpoint table definitions and setup. Its SQLite saver uses `checkpoints` and `writes`. The PostgreSQL saver uses `checkpoint_migrations`, `checkpoints`, `checkpoint_blobs`, and `checkpoint_writes`.
- Thread identity is `account-id:history-key[:conversation-id]`. The client supplies the optional conversation ID. Preserve the legacy key mappings in [architecture](ARCHITECTURE.md).
- No schema change came with conversation hardening. Checkpoint state now also holds `context_trail` (the last three tentative assessments: emotion, intensity, intent, strategy, and a topic of up to 60 characters), per-turn token and call counters, user messages with IDs `turn-<turn_id>` when the client sent one, and a `saathi_crisis` flag in the response metadata of fixed crisis replies. Retries read these to answer a repeated `turn_id`.
- Checkpointing can persist messages and inferred turn metadata. A bounded current message list and prompt budget limit recent context. Older snapshots can remain. The app has no checkpoint purge or export endpoint, and browser chat clearing leaves previously written server records in place.

## Saved detail lifecycle

- Capture and retrieval require both `remember` and `save_details`. The second setting is off by default. Saved details start private to the companion that saved them.
- The app considers up to two candidates per turn. Only source-text quotes of 4–200 characters in the preference, goal, or event categories can be saved. Local filters and case-insensitive deduplication reduce inappropriate or repeated capture. Filter coverage is limited. Crisis turns skip capture.
- Defaults are 20 details per companion, 90-day expiration, and up to four eligible details in turn context. API listing and consented retrieval lazily remove expired details for the account. Retrieval ranks recent candidates by word overlap.
- Listing and sharing Partner details require an adult profile. Deletion is always allowed. Retrieval for an account without an adult profile skips shared details from Partner scopes.
- Sharing exposes the item to other companions for future consented turns within the same account. Making it private or deleting it changes future detail retrieval. Earlier conversation messages and checkpoints have a separate lifecycle. [Memory implementation](../backend/app/db/memory.py)

## Browser storage

| Key | Content |
| --- | --- |
| `saathi_preferences:<account-id>` | Partner choice, theme, chat history/consent toggles, voice replies and playback preferences, and relaxation motion setting. |
| `saathi_chats:<account-id>` | Visible thread IDs, messages, timestamps, unread state, and any returned reply audio stored with messages. User messages may carry `turnId`, `status` (`sending` or `failed`), `failure` (`{text, retryable}`), and `voiceMode`. On load, `sending` becomes an interrupted failure. Temporary chats stay in memory. |
| `saathi_diary:<account-id>` | Journal content, dates, moods, categories, and tags as local browser data. |
| `saathi_daily_mood:<account-id>` | Latest Home mood check-in and its local calendar date. |
| `saathi_name:<account-id>` | Legacy preferred-name fallback for onboarding. |
| `saathi_navigation_collapsed` | Sidebar collapsed state shared by accounts on the browser. |

Browser storage is scoped by origin and, for user records, the account key. Sign-out leaves these keys in place. The app does not add its own encryption or cross-device sync to browser storage. The browser keeps sent user recordings in memory for playback and retries during the current visit. Temporary chats send up to 12 recent turns (6,000 characters) with each request. The server uses them for that turn's prompt only and does not store them, although they reach Groq as part of the prompt. Transcribed messages and companion audio can be saved with normal history. The anonymous prototype’s unsuffixed keys are not imported into signed-in accounts.

## Migrations

[Alembic](../backend/app/db/migrations/) versions the application tables. LangGraph still creates and upgrades its own checkpoint tables, and Alembic ignores them.

| Revision | Change |
| --- | --- |
| `0001_baseline` | Brings an empty database, or one written by the earlier startup DDL, to the four original tables. It renames `usuage_events` when `usage_events` is absent and adds the missing profile columns and the `is_shared` flag. Rows are left in place. If both usage tables exist, neither is merged or removed. The frozen schema lives in [baseline.py](../backend/app/db/baseline.py). |
| `0002_provider_usage_daily` | Adds `provider_usage_daily`. Skips creation if a pre-Alembic development database already has it. |

- **Startup.** With `DB_AUTO_MIGRATE=true` (the default), startup upgrades to the latest revision in one transaction. On PostgreSQL, an advisory lock prevents concurrent workers from migrating at the same time.
- **Separate deploy step.** Set `DB_AUTO_MIGRATE=false` and run `python -m app.db.migrate` from `backend/`. Startup then refuses a schema that is not at the latest revision.
- **New schema changes.** Change the models, then run `alembic revision --autogenerate -m "<change>" --rev-id 0003_<name>` from `backend/`. Review the generated file, add a `downgrade`, and confirm `alembic check` reports no drift. Get approval before merging a schema change (AGENTS.md rule 10). Test it on a copy of representative data.
- **Rollback.** Back up the app database and the checkpoint store together before upgrading. On SQLite, copy `saathi.db` and `checkpoints.db`. On PostgreSQL, use `pg_dump`. The previous code (`5a648f2`) runs against an upgraded database without a downgrade because it ignores `alembic_version` and `provider_usage_daily`. `alembic downgrade 0001_baseline` drops only the usage counters. Downgrading past the baseline is refused because it would drop user data. Restore the backup instead.
- **Verification.** Tests run both revisions on fresh and legacy SQLite databases, check that the models match the migrations, and test downgrade and refusal. A scratch copy of a local development database kept every row count after upgrading. PostgreSQL migrations are unverified against a live server.

Switching database backends does not transfer data. Ownership is logical through the account ID, with no foreign keys or cascades. See the [backend setup](../backend/README.md#upgrade-existing-data).
