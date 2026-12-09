from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Audexa — Real-Time Multilingual STT"
    app_env: str = Field(default="development", alias="APP_ENV")
    host: str = Field(default="127.0.0.1", alias="HOST")
    port: int = Field(default=8500, alias="PORT")

    # Relational Database URL:
    # - PostgreSQL: postgresql://user:pass@localhost:5432/audexa
    # - MySQL:      mysql+pymysql://user:pass@localhost:3306/audexa
    # - SQLite:     sqlite:///./data/transcriptions.db (zero-config local/test fallback)
    database_url: str = Field(
        default=f"sqlite:///{(BASE_DIR / 'data' / 'transcriptions.db').as_posix()}",
        alias="DATABASE_URL",
    )

    # STT Engine configuration: browser | gemini | groq-whisper
    stt_engine: str = Field(default="browser", alias="STT_ENGINE")

    # API credentials can also be supplied per session from the UI.
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-3.8-flash", alias="GEMINI_MODEL")
    groq_api_key: str = Field(default="", alias="GROQ_API_KEY")
    groq_model: str = Field(default="whisper-large-v3-turbo", alias="GROQ_MODEL")

    # Audio streaming defaults
    sample_rate: int = Field(default=16000, alias="AUDIO_SAMPLE_RATE")
    max_upload_mb: int = Field(default=25, alias="MAX_UPLOAD_MB")


@lru_cache
def get_settings() -> Settings:
    return Settings()
