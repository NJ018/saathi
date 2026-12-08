from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
  model_config= SettingsConfigDict(env_file=".env", extra="ignore")
  
  groq_api_key:str =""
  elevenlabs_api_key: str=""
  
  chat_model: str = "openai/gpt-oss-120b"
  judge_model: str = "openai/gpt-oss-20b"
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
  
  
settings= Settings()
