from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache

class Settings(BaseSettings):
    # App Settings
    APP_NAME: str = "RevOps AI Engine"
    DEBUG: bool = True
    
    # AI API Keys (Required - will throw error if missing from .env)
    GOOGLE_API_KEY: str
    TAVILY_API_KEY: str
    
    # Database
    DATABASE_URL: str = "postgresql+asyncpg://user:pass@localhost/revops_db"

    MODEL_NAME: str = "gemini-2.0-flash" 

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

@lru_cache
def get_settings():
    """
    Returns a cached instance of settings so we don't 
    re-read the .env file on every call.
    """
    return Settings()

settings = get_settings()