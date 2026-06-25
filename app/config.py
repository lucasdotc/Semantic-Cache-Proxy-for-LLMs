from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    
    redis_url: str = "redis://localhost:6379"
    upstream_url: str = "https://api.openai.com/v1"
    upstream_api_key: Optional[str] = None
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    distance_threshold: float = 0.15
    cache_ttl_seconds: int = 3600
    cache_key_mode: str = "full" # options: "full", "last_user"
   

settings = Settings()
