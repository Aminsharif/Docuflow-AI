"""Application settings loaded from environment variables or a local .env file."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app import __version__

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
Environment = Literal["development", "test", "staging", "production"]

_DEFAULT_APP_SECRET = "dev-only-change-me"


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
    app_secret_key: str = Field(default=_DEFAULT_APP_SECRET, min_length=16)
    log_level: LogLevel = "INFO"

    database_url: str | None = None
    test_database_url: str | None = None
    db_pool_size: int = 5

    session_cookie_name: str = "docuflow_session"
    csrf_cookie_name: str = "docuflow_csrf"
    active_org_cookie_name: str = "docuflow_org"
    session_ttl_minutes: int = Field(default=720, gt=0)
    cookie_secure: bool = False

    login_rate_limit_attempts: int = Field(default=10, gt=0)
    login_rate_limit_window_seconds: int = Field(default=300, gt=0)
    registration_rate_limit_attempts: int = Field(default=5, gt=0)
    registration_rate_limit_window_seconds: int = Field(default=3600, gt=0)

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @model_validator(mode="after")
    def _validate_production_safety(self) -> Self:
        if self.is_production:
            if self.app_secret_key == _DEFAULT_APP_SECRET:
                raise ValueError("APP_SECRET_KEY must be set in production.")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production.")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached settings for the running process."""
    return Settings()
