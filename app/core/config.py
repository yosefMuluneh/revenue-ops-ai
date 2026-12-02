from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "RevOps AI Engine"

    DATABASE_URL: str

    CLERK_SECRET_KEY: str | None = None
    CLERK_JWT_KEY: str | None = None
    CLERK_ISSUER: str | None = None
    CLERK_AUTHORIZED_PARTIES: str = "http://localhost:5173,http://127.0.0.1:5173"\n    CORS_ALLOWED_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173"
    LEGACY_WORKSPACE_OWNER_EMAIL: str | None = None

    GROQ_API_KEY: str
    MODEL_NAME: str = "openai/gpt-oss-120b"
    SERPER_API_KEY: str

    DB_ECHO: bool = False
    LOG_LEVEL: str = "INFO"

    RESEARCH_TIMEOUT_SECONDS: float = 10.0
    RESEARCH_MAX_RETRIES: int = 2
    RESEARCH_RETRY_BASE_DELAY: float = 0.5

    # LangSmith observability is explicitly opt-in.
    LANGSMITH_TRACING_ENABLED: bool = False
    LANGSMITH_API_KEY: str | None = None
    LANGSMITH_PROJECT: str = "revops-ai"

    @model_validator(mode="after")
    def validate_langsmith_configuration(self):
        if self.LANGSMITH_TRACING_ENABLED and not self.LANGSMITH_API_KEY:
            raise ValueError(
                "LANGSMITH_API_KEY is required when "
                "LANGSMITH_TRACING_ENABLED=true"
            )
        return self

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )


def get_settings() -> Settings:
    return Settings()


settings = get_settings()
