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
  
  database_url: str="sqlite+aiosqlite:///./saathi.db"
  checkpoint_path: str="./checkpoints.db"
  cors_origins: list[str]=  ["http://localhost:5173"]
  
  late_hour: str= "4 AM"
  session_limit: str= "120 minutes"
  max_checker_retries: int= 2
  ai_notice_every_hours: int= 3
  helpline: str= "Tele-MANAS at 14416 (free, 24/7, Hindi and other languages)"
  
  
settings= Settings()
