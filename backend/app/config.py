import re
from typing import Literal

from pydantic import Field, field_validator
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
  
  database_url: str="sqlite+aiosqlite:///./saathi.db"
  checkpoint_path: str="./checkpoints.db"
  cors_origins: list[str]=  ["http://localhost:5173"]
  supabase_url: str = ""
  supabase_publishable_key: str = ""
  auth_cookie_secure: bool = True
  auth_session_days: int = Field(default=30, ge=1, le=90)
  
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
  rate_limit_chat: str = "30/minute"
  rate_limit_voice: str = "12/minute"
  rate_limit_writes: str = "120/minute"

  # Provider timeouts (seconds) and bounded retries for each provider call.
  provider_max_retries: int = Field(default=1, ge=0, le=3)
  groq_timeout_seconds: float = Field(default=30, ge=1, le=120)
  stt_timeout_seconds: float = Field(default=30, ge=1, le=120)
  tts_timeout_seconds: float = Field(default=30, ge=1, le=120)
  supabase_timeout_seconds: float = Field(default=8, ge=1, le=30)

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
  twenty_questions_action_attempts: int = Field(default=3, ge=1, le=5)    # for each companion's turn
  twenty_questions_host_attempts: int = Field(default=2, ge=1, le=3)      # for each answer a companion host writes
  twenty_questions_guess_reactions: int = Field(default=1, ge=0, le=1)    # a line after a wrong guess
  twenty_questions_closing_reactions: int = Field(default=2, ge=0, le=3)  # lines once the game is over
  twenty_questions_follow_up_requests: int = Field(default=2, ge=1, le=3)  # each table talk message
  twenty_questions_follow_ups: int = Field(default=3, ge=0, le=10)        # table talk messages during one turn
  twenty_questions_requests_per_match: int = Field(default=100, ge=0, le=400)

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
                   "rate_limit_verify_email", "rate_limit_chat", "rate_limit_voice", "rate_limit_writes")
  @classmethod
  def validate_rate_rule(cls, value: str) -> str:
    value = value.strip().lower()
    if not RATE_RULE.match(value):
      raise ValueError('use "<count>/<second|minute|hour|day>" or "off"')
    return value


settings= Settings()
