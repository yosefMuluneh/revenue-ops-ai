from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # --- APP SETTINGS ---
    PROJECT_NAME: str = "RevOps AI Engine"
    
    # --- DATABASE SETTINGS ---
    DATABASE_URL: str
    
    # --- AI SETTINGS (Updated for Groq) ---
    GROQ_API_KEY: str  # This is now required
    MODEL_NAME: str = "llama-3.3-70b-versatile"
    SERPER_API_KEY: str


    model_config = SettingsConfigDict(
        env_file=".env", 
        extra="ignore" # This prevents errors if you have extra keys in .env
    )

def get_settings():
    return Settings()

settings = get_settings()