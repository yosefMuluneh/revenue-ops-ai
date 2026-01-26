from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache

class Settings(BaseSettings):
    # App Settings
    APP_NAME: str = "RevOps AI Engine"
    DEBUG: bool = True
    
    # AI API Keys (Required - will throw error if missing from .env)
    OPENAI_API_KEY: str
    TAVILY_API_KEY: str
    
    # Database
    DATABASE_URL: str = "postgresql+asyncpg://user:pass@localhost/revops_db"

    # Pydantic Settings Config
    model_config = SettingsConfigDict(
        env_file=".env", 
        env_file_encoding="utf-8",
        extra="ignore" # Ignore extra env vars not defined here
    )

@lru_cache
def get_settings():
    """
    Returns a cached instance of settings so we don't 
    re-read the .env file on every call.
    """
    return Settings()

settings = get_settings()