import re
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

RATE_RULE = re.compile(r"^(?:off|\d+/(?:second|minute|hour|day))$")


class Settings(BaseSettings):
  model_config= SettingsConfigDict(env_file=".env", extra="ignore")
  
  groq_api_key:str =""
  elevenlabs_api_key: str=""
  
  chat_model: str = "openai/gpt-oss-120b"
  judge_model: str = "openai/gpt-oss-20b"
  guard_model: str = "openai/gpt-oss-safeguard-20b"
  stt_model: str = "whisper-large-v3"
  
  tts_model: str= "eleven_multilingual_v2"
  default_voice_id: str =""
  character_voice_ids: dict[str, str] = Field(default_factory=dict)
  # Spoken replies and Relax narration through ElevenLabs. Off for the first release, until licensing,
  # voices and budgets are in place; voice notes are still transcribed. A zero usage limit means
  # unlimited, so this switch, not a limit, is what turns speech off.
  tts_enabled: bool = False
  # The Voice Lounge's voice choices. The screen is deferred to a later release (docs/VOICE_LOUNGE.md);
  # the frontend has its own VITE_VOICE_LOUNGE_ENABLED.
  voice_lounge_enabled: bool = False

  database_url: str="sqlite+aiosqlite:///./saathi.db"
  checkpoint_path: str="./checkpoints.db"
  cors_origins: list[str]=  ["http://localhost:5173"]
  supabase_url: str = ""
  supabase_publishable_key: str = ""
  auth_cookie_secure: bool = True
  auth_session_days: int = Field(default=30, ge=1, le=90)
  # How long an email-code confirmation for a sensitive action lasts on its session (S11). Never over 10.
  recent_auth_minutes: int = Field(default=10, ge=1, le=10)
  # Who can create an account by signing in (docs/DEPLOYMENT.md#beta-access). `open`: any address gets a code,
  # and its first sign-in creates the account. `invite`: only addresses that already have a Supabase user (invited
  # from the Supabase dashboard) get a code; any other address gets the same answer and no email. The production
  # image sets `invite`, and staging and production refuse `open`.
  auth_signups: Literal["open", "invite"] = "open"
  # The youngest age that may use JoySide AI. 1 (development) changes nothing. Otherwise a profile younger than
  # this can't be saved, and no companion answers an account without a saved age at least this high. The production
  # image sets 18, and staging and production refuse less.
  minimum_age: int = Field(default=1, ge=1, le=100)

  # Account deletion (docs/SETTINGS_PRIVACY.md#account-deletion). Unavailable, and refused, until all three
  # are set: the Supabase secret key (backend only, never logged or sent to the browser) for deleting the
  # sign-in identity; the deletion ledger, a file outside the database's backup and restore boundary; and how
  # many days the database's backups go back, confirmed for the deployment, which sets how long finished
  # deletions are remembered (that plus the margin).
  supabase_secret_key: SecretStr = SecretStr("")
  account_deletion_ledger_path: str = ""
  account_deletion_backup_days: int = Field(default=0, ge=0, le=3650)
  account_deletion_margin_days: int = Field(default=14, ge=1, le=365)
  # The deletion worker: whether this process runs one (it also purges deleted conversations' checkpoints),
  # how often it looks for work, how long a claim lasts unrenewed, rows per batch.
  account_deletion_worker_enabled: bool = True
  account_deletion_worker_seconds: float = Field(default=60, ge=1, le=3600)
  account_deletion_lease_seconds: int = Field(default=300, ge=60, le=3600)
  account_deletion_batch_rows: int = Field(default=500, ge=10, le=10_000)
  # A deletion intent with no marker older than this is reported as unresolved (by count). Its age alone never
  # closes it: reconciling quarantines it after a restore, or an operator releases it (python -m app.accounts).
  account_deletion_intent_minutes: int = Field(default=30, ge=5, le=1440)
  # The deletion ledger's protection (docs/DEPLOYMENT.md#the-deletion-ledger). In `staging` and `production` the
  # backend refuses to start without a verified, bound ledger on a mounted volume, and refuses unsafe settings
  # (app.deployment). The production image sets `production`. A database bound to a ledger (`ledger init`) is
  # protected whatever this says.
  saathi_environment: Literal["development", "staging", "production"] = "development"
  # Development only: make `ledger init` require a mounted volume. Staging and production always require one,
  # and a database bound to a ledger keeps the rule it was bound with.
  account_deletion_ledger_require_mount: bool = False
  # How often a running backend re-verifies the ledger (only what was added since, unless it was replaced).
  ledger_check_seconds: float = Field(default=15, ge=1, le=300)
  # Compaction waits until at least this many old lines can go.
  ledger_compact_min_lines: int = Field(default=200, ge=1, le=1_000_000)
  
  late_hour: str= "4 AM"
  session_limit: str= "120 minutes"
  max_checker_retries: int = Field(default=1, ge=0, le=3)
  history_message_limit: int = Field(default=12, ge=2, le=40)
  history_char_budget: int = Field(default=12000, ge=1000, le=32000)
  max_turn_output_tokens: int = Field(default=1600, ge=512, le=4096)
  conversation_timezone: str = "Asia/Kolkata"
  memory_max_items: int = Field(default=20, ge=1, le=100)
  memory_context_items: int = Field(default=4, ge=1, le=8)
  memory_ttl_days: int = Field(default=90, ge=1, le=365)
  # Details the user wrote or kept (docs/MEMORY_LANE.md#retention-and-eviction): never evicted, refused when full.
  memory_kept_items: int = Field(default=50, ge=1, le=500)
  memory_account_kept_items: int = Field(default=300, ge=1, le=5000)
  ai_notice_every_hours: int= 3
  helpline: str= "Tele-MANAS at 14416 (free, 24/7, Hindi and other languages)"

  # Logging. JSON lines suit hosted log collectors; text is easier to read locally.
  log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
  log_format: Literal["json", "text"] = "json"

  # Schema migrations. When false, run `python -m app.db.migrate` before starting.
  db_auto_migrate: bool = True

  # Request size limits.
  max_request_bytes: int = Field(default=1_048_576, ge=16_384, le=16_777_216)
  max_audio_bytes: int = Field(default=10_485_760, ge=65_536, le=26_214_400)
  max_message_chars: int = Field(default=12_000, ge=500, le=32_000)

  # Per-process request rate limits: "<count>/<second|minute|hour|day>" or "off".
  rate_limits_enabled: bool = True
  rate_limit_otp_ip: str = "30/hour"
  rate_limit_otp_email: str = "5/hour"
  rate_limit_verify_ip: str = "60/hour"
  rate_limit_verify_email: str = "10/hour"
  # Confirming a sensitive action with an email code (S11), per account, on top of the email and IP limits above.
  rate_limit_recent_auth_account: str = "5/hour"
  rate_limit_recent_verify_account: str = "10/hour"
  # Pages of the account's server export (S16), per account.
  rate_limit_export: str = "300/hour"
  rate_limit_chat: str = "30/minute"
  rate_limit_voice: str = "12/minute"
  rate_limit_writes: str = "120/minute"
  rate_limit_group_chat: str = "20/minute"
  # Starting an account deletion, per account, and reading a deletion's status, per address.
  rate_limit_account_deletion: str = "5/hour"
  rate_limit_deletion_status: str = "120/hour"

  # Provider timeouts (seconds) and bounded retries for each provider call.
  provider_max_retries: int = Field(default=1, ge=0, le=3)
  groq_timeout_seconds: float = Field(default=30, ge=1, le=120)
  stt_timeout_seconds: float = Field(default=30, ge=1, le=120)
  tts_timeout_seconds: float = Field(default=30, ge=1, le=120)
  supabase_timeout_seconds: float = Field(default=8, ge=1, le=30)
  # At most this many requests that call a provider (a chat turn, a group turn, a written story, a voice note)
  # run at once in this process; others wait up to PROVIDER_QUEUE_SECONDS, then answer 503 `busy` and give their
  # budget back (app.services.provider_gate). One Uvicorn worker makes this the deployment's cap.
  provider_max_concurrency: int = Field(default=8, ge=1, le=64)
  provider_queue_seconds: float = Field(default=20, ge=0, le=120)

  # Daily provider budgets in UTC days. 0 disables an individual limit.
  usage_limits_enabled: bool = True
  usage_daily_chat_turns: int = Field(default=200, ge=0)
  usage_daily_chat_tokens: int = Field(default=0, ge=0)
  usage_daily_voice_notes: int = Field(default=50, ge=0)
  usage_daily_tts_characters: int = Field(default=5_000, ge=0)
  usage_global_daily_chat_turns: int = Field(default=2_000, ge=0)
  usage_global_daily_chat_tokens: int = Field(default=0, ge=0)
  usage_global_daily_voice_notes: int = Field(default=500, ge=0)
  usage_global_daily_tts_characters: int = Field(default=50_000, ge=0)
  usage_retention_days: int = Field(default=90, ge=7, le=730)

  # Optional companion chat during a game (Play Together). Moves and reactions never
  # call a model; only messages the user sends do, and each counts as a chat turn.
  games_chat_enabled: bool = True
  games_chat_per_match: int = Field(default=50, ge=0, le=200)
  # Table talk with two or more companions. Each companion's reply is one model call and one chat turn.
  games_talk_max_replies: int = Field(default=3, ge=1, le=3)       # companions answering one message
  games_talk_follow_ups: int = Field(default=1, ge=0, le=2)        # of those, unasked
  games_talk_cooldown: int = Field(default=1, ge=0, le=20)         # messages between unasked replies
  games_talk_extra_seconds: float = Field(default=10, ge=1, le=60)  # for all replies after the first
  games_talk_context_chars: int = Field(default=4_000, ge=500, le=12_000)
  games_talk_reply_tokens: int = Field(default=900, ge=512, le=4096)
  # Truth or Dare. Moves never call a model; each companion line written for the moment is one model
  # request and one chat turn. Failed attempts count too.
  truth_or_dare_exchange_requests: int = Field(default=3, ge=1, le=3)    # a challenge, its answer and reactions
  truth_or_dare_follow_up_requests: int = Field(default=2, ge=1, le=3)   # for each message the user adds after
  truth_or_dare_follow_ups: int = Field(default=3, ge=0, le=10)          # messages the user may add to one turn
  truth_or_dare_requests_per_match: int = Field(default=90, ge=0, le=300)
  # Would You Rather. Each companion's choice and its explanation are one model request; lines after a
  # reveal are one each. Failed attempts count too.
  would_you_rather_vote_attempts: int = Field(default=2, ge=1, le=3)       # for each choice: one, and a retry
  would_you_rather_reaction_requests: int = Field(default=2, ge=0, le=3)   # lines after a reveal
  would_you_rather_reactions: int = Field(default=1, ge=0, le=1)           # of those, planned by the game
  would_you_rather_follow_up_requests: int = Field(default=2, ge=1, le=3)  # for each message the user adds
  would_you_rather_follow_ups: int = Field(default=3, ge=0, le=10)         # messages the user may add to a round
  would_you_rather_requests_per_match: int = Field(default=120, ge=0, le=400)
  # 20 Questions. A guesser's question or guess, and what it says with it, is one model request; so is a
  # companion host's answer its mystery's facts don't cover, and each reaction or table talk reply. Failed
  # attempts count too.
  twenty_questions_action_attempts: int = Field(default=3, ge=1, le=5)    # for each of the companion's turns
  twenty_questions_host_attempts: int = Field(default=2, ge=1, le=3)      # for each answer about its own secret
  twenty_questions_closing_reactions: int = Field(default=2, ge=0, le=3)  # its line once the game is over (0: none)
  twenty_questions_follow_up_requests: int = Field(default=2, ge=1, le=3)  # each table talk message
  twenty_questions_follow_ups: int = Field(default=3, ge=0, le=10)        # table talk messages during one turn
  twenty_questions_requests_per_match: int = Field(default=100, ge=0, le=400)

  # Group Chats (docs/GROUP_CHATS.md). One user message is one generation cycle: one structured model
  # request for every reply, plus at most one regeneration and the guard check, budgeted as one chat turn.
  group_chat_min_companions: int = Field(default=2, ge=2, le=6)
  group_chat_max_companions: int = Field(default=6, ge=2, le=8)
  group_chat_max_groups: int = Field(default=30, ge=5, le=100)          # active groups per account, presets included
  group_chat_max_replies: int = Field(default=3, ge=1, le=3)            # companion replies to one message
  group_chat_everyone_candidates: int = Field(default=4, ge=2, le=6)    # considered when the user speaks to everyone
  group_chat_message_chars: int = Field(default=2_000, ge=200, le=4_000)
  group_chat_reply_chars: int = Field(default=600, ge=200, le=1_200)
  group_chat_context_messages: int = Field(default=24, ge=1, le=60)     # the latest message included
  group_chat_context_chars: int = Field(default=6_000, ge=2_000, le=16_000)
  group_chat_stored_messages: int = Field(default=2_000, ge=100, le=20_000)
  group_chat_memory_items: int = Field(default=20, ge=1, le=100)
  group_chat_memory_days: int = Field(default=90, ge=1, le=365)
  group_chat_memory_context_items: int = Field(default=4, ge=1, le=8)
  group_chat_generation_attempts: int = Field(default=2, ge=1, le=2)    # the request and one regeneration
  group_chat_reply_tokens: int = Field(default=1_600, ge=512, le=4_096)
  group_chat_lease_seconds: int = Field(default=150, ge=30, le=600)
  group_chat_generations_per_account: int = Field(default=2, ge=1, le=5)
  group_image_bytes: int = Field(default=524_288, ge=16_384, le=2_097_152)
  group_image_side: int = Field(default=512, ge=64, le=1_024)            # stored images fit in this square
  group_image_max_side: int = Field(default=8_000, ge=512, le=16_000)    # uploads larger than this are refused
  group_image_max_pixels: int = Field(default=24_000_000, ge=1_000_000, le=100_000_000)

  # Relax Together (docs/RELAX_TOGETHER.md). Finished session records are kept at most a year and generated
  # stories at most 30 days, as approved; startup removes older ones.
  relax_history_days: int = Field(default=365, ge=1, le=365)
  relax_idle_days: int = Field(default=7, ge=1, le=30)                   # an open session left this long is closed
  relax_story_days: int = Field(default=30, ge=1, le=30)
  relax_story_daily_limit: int = Field(default=5, ge=0, le=20)          # stories delivered per account per UTC day
  relax_story_global_daily_limit: int = Field(default=0, ge=0)         # across all accounts; 0 is no limit
  relax_story_saved_limit: int = Field(default=10, ge=1, le=30)         # generated stories an account keeps at once
  relax_story_daily_attempts: int = Field(default=10, ge=1, le=40)      # writing attempts per account per UTC day, never given back
  relax_story_global_daily_attempts: int = Field(default=0, ge=0)      # across all accounts; 0 is no limit
  relax_story_attempts: int = Field(default=2, ge=1, le=2)              # the request and one rewrite if checks fail
  relax_story_output_tokens: int = Field(default=3_000, ge=1_000, le=6_000)
  relax_narration_chars: int = Field(default=4_500, ge=500, le=9_000)   # longest text narrated in one request

  # My Diary's cloud journal (docs/MY_DIARY.md). Off unless the deployment turns it on; each account then
  # chooses for itself. Entries never expire. Deletion markers hold no writing and are kept for
  # diary_marker_days so a device that was away can't bring a deleted entry back.
  diary_cloud_enabled: bool = False
  diary_body_chars: int = Field(default=50_000, ge=1_000, le=200_000)
  diary_max_entries: int = Field(default=1_000, ge=10, le=100_000)             # cloud entries per account
  diary_max_bytes: int = Field(default=1_048_576, ge=65_536, le=67_108_864)    # UTF-8 bytes of titles, bodies and tags per account
  diary_import_batch: int = Field(default=25, ge=1, le=100)
  diary_marker_days: int = Field(default=30, ge=1, le=365)
  diary_total_bytes: int = Field(default=0, ge=0)        # deployment-wide stored diary content; 0 is no limit
  diary_max_accounts: int = Field(default=0, ge=0)       # accounts that may turn the cloud journal on; 0 is no limit
  diary_discuss_chars: int = Field(default=2_000, ge=200, le=2_000)            # longest excerpt shared with a companion
  rate_limit_diary_search: str = "60/minute"

  # Mood Insights' cloud mood history (docs/MOOD_INSIGHTS.md). Off unless the deployment turns it on; each
  # account then chooses for itself, separately from the cloud journal. Check-ins never expire. Deletion
  # markers hold no mood, note or date and are kept for mood_marker_days.
  mood_cloud_enabled: bool = False
  mood_note_chars: int = Field(default=600, ge=100, le=2_000)
  mood_max_checkins: int = Field(default=2_000, ge=100, le=50_000)              # cloud check-ins per account
  mood_max_note_bytes: int = Field(default=262_144, ge=16_384, le=16_777_216)   # UTF-8 bytes of notes per account
  mood_import_batch: int = Field(default=25, ge=1, le=100)
  mood_marker_days: int = Field(default=30, ge=1, le=365)
  mood_total_checkins: int = Field(default=0, ge=0)     # deployment-wide stored check-ins; 0 is no limit
  mood_total_bytes: int = Field(default=0, ge=0)        # deployment-wide stored note bytes; 0 is no limit
  mood_max_accounts: int = Field(default=0, ge=0)       # accounts that may turn the cloud history on; 0 is no limit
  mood_discuss_chars: int = Field(default=1_000, ge=200, le=2_000)              # longest note excerpt shared with a companion

  # Stockfish, which chooses companions' chess moves (docs/CHESS.md). An empty path looks in backend/.engines, then on PATH.
  chess_engine_path: str = ""
  chess_engine_processes: int = Field(default=1, ge=1, le=8)         # searches running at once
  chess_engine_threads: int = Field(default=1, ge=1, le=16)          # more than 1 makes moves unrepeatable
  chess_engine_hash_mb: int = Field(default=16, ge=1, le=1024)
  chess_engine_max_nodes: int = Field(default=1_000_000, ge=1_000)   # caps every difficulty level
  chess_engine_move_seconds: float = Field(default=3, ge=0.1, le=30)
  chess_engine_start_seconds: float = Field(default=10, ge=1, le=60)
  chess_engine_wait_seconds: float = Field(default=10, ge=0.1, le=60)  # in line behind other searches

  # Operator metrics at GET /internal/metrics with "Authorization: Bearer <token>".
  # Empty disables the endpoint (404). Use a long random value.
  metrics_token: str = ""
  # Provider prices in USD, used only to estimate cost in metrics. 0 = not configured (reported as null).
  cost_groq_input_per_million: float = Field(default=0, ge=0)
  cost_groq_output_per_million: float = Field(default=0, ge=0)
  cost_groq_per_voice_note: float = Field(default=0, ge=0)
  cost_elevenlabs_per_thousand_characters: float = Field(default=0, ge=0)

  @field_validator("rate_limit_otp_ip", "rate_limit_otp_email", "rate_limit_verify_ip",
                   "rate_limit_verify_email", "rate_limit_recent_auth_account", "rate_limit_recent_verify_account", "rate_limit_export", "rate_limit_chat", "rate_limit_voice", "rate_limit_writes",
                   "rate_limit_group_chat", "rate_limit_diary_search", "rate_limit_account_deletion",
                   "rate_limit_deletion_status")
  @classmethod
  def validate_rate_rule(cls, value: str) -> str:
    value = value.strip().lower()
    if not RATE_RULE.match(value):
      raise ValueError('use "<count>/<second|minute|hour|day>" or "off"')
    return value


settings= Settings()
