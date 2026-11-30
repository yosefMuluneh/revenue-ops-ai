from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "RevOps AI Engine"

    DATABASE_URL: str

    GROQ_API_KEY: str
    MODEL_NAME: str = "llama-3.3-70b-versatile"
    SERPER_API_KEY: str

    DB_ECHO: bool = False
    LOG_LEVEL: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )


def get_settings() -> Settings:
    return Settings()


settings = get_settings()
