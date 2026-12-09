"""Application settings loaded from environment variables or a local .env file."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

from app import __version__

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
Environment = Literal["development", "test", "staging", "production"]


class Settings(BaseSettings):
    """Typed application settings.

    Environment variable names are case-insensitive, so ``APP_ENV`` maps to
    ``app_env``. The local ``.env`` at the repository root is read when present;
    production deployments should supply real environment variables instead.
    """

    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Environment = "development"
    app_name: str = "DocuFlow AI"
    app_version: str = __version__
    app_base_url: str = "http://localhost:3000"
    log_level: LogLevel = "INFO"

    database_url: str | None = None
    test_database_url: str | None = None
    db_pool_size: int = 5

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    """Return cached settings for the running process."""
    return Settings()
