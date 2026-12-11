"""Application settings loaded from environment variables or a local .env file."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app import __version__

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
Environment = Literal["development", "test", "staging", "production"]
StorageBackend = Literal["local", "r2"]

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

    storage_backend: StorageBackend = "local"
    local_storage_path: str = "./.local-storage"
    presign_ttl_seconds: int = Field(default=300, gt=0, le=3600)
    r2_account_id: str | None = None
    r2_access_key_id: str | None = None
    r2_secret_access_key: str | None = None
    r2_bucket: str | None = None
    r2_endpoint: str | None = None

    login_rate_limit_attempts: int = Field(default=10, gt=0)
    login_rate_limit_window_seconds: int = Field(default=300, gt=0)
    registration_rate_limit_attempts: int = Field(default=5, gt=0)
    registration_rate_limit_window_seconds: int = Field(default=3600, gt=0)
    email_verification_ttl_minutes: int = Field(default=1440, gt=0, le=10080)
    password_reset_ttl_minutes: int = Field(default=60, gt=0, le=1440)
    invitation_ttl_hours: int = Field(default=168, gt=0, le=720)
    password_reset_rate_limit_attempts: int = Field(default=5, gt=0)
    password_reset_rate_limit_window_seconds: int = Field(default=3600, gt=0)
    email_provider: Literal["console", "smtp"] = "console"
    email_from: str | None = None
    email_reply_to: str | None = None
    email_api_key: str | None = None
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, gt=0, le=65535)
    smtp_secure: bool = False
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    upload_rate_limit_attempts: int = Field(default=30, gt=0)
    upload_rate_limit_window_seconds: int = Field(default=300, gt=0)
    upload_org_quota_per_hour: int = Field(default=100, gt=0, le=10_000)
    process_rate_limit_attempts: int = Field(default=60, gt=0)
    process_rate_limit_window_seconds: int = Field(default=60, gt=0)
    review_rate_limit_attempts: int = Field(default=60, gt=0)
    review_rate_limit_window_seconds: int = Field(default=60, gt=0)
    validation_rate_limit_attempts: int = Field(default=60, gt=0)
    validation_rate_limit_window_seconds: int = Field(default=60, gt=0)
    integration_rate_limit_attempts: int = Field(default=30, gt=0)
    integration_rate_limit_window_seconds: int = Field(default=60, gt=0)
    execution_retry_rate_limit_attempts: int = Field(default=20, gt=0)
    execution_retry_rate_limit_window_seconds: int = Field(default=60, gt=0)
    callback_rate_limit_attempts: int = Field(default=120, gt=0)
    callback_rate_limit_window_seconds: int = Field(default=60, gt=0)
    rate_limit_enabled: bool = True

    job_poll_interval_seconds: float = Field(default=2.0, gt=0)
    job_lease_seconds: int = Field(default=300, gt=0)
    job_max_attempts: int = Field(default=5, gt=0, le=20)
    job_retry_base_seconds: int = Field(default=5, gt=0)
    job_retry_max_seconds: int = Field(default=300, gt=0)
    validation_max_results: int = Field(default=500, ge=50, le=5000)

    integration_encryption_key: str | None = None
    integration_test_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    outbox_dispatch_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    outbox_max_attempts: int = Field(default=5, gt=0, le=20)
    outbox_retry_base_seconds: int = Field(default=5, gt=0)
    outbox_retry_max_seconds: int = Field(default=300, gt=0)
    outbox_lease_seconds: int = Field(default=300, gt=0)

    demo_mode: bool = False
    demo_session_ttl_minutes: int = Field(default=60, gt=0, le=1440)
    demo_revalidate_quota: int = Field(default=10, ge=0, le=100)
    demo_review_quota: int = Field(default=20, ge=0, le=100)
    demo_approval_quota: int = Field(default=5, ge=0, le=100)
    demo_session_rate_limit_attempts: int = Field(default=5, gt=0)
    demo_session_rate_limit_window_seconds: int = Field(default=3600, gt=0)
    demo_cleanup_interval_seconds: int = Field(default=300, gt=0)
    maintenance_token: str | None = None

    document_retention_days: int = Field(default=0, ge=0, le=3650)
    retention_cleanup_interval_seconds: int = Field(default=3600, gt=0)
    retention_batch_size: int = Field(default=100, gt=0, le=1000)

    max_upload_mb: int = Field(default=10, gt=0, le=50)
    max_pages: int = Field(default=25, gt=0, le=100)
    max_extracted_text_chars: int = Field(default=200_000, gt=0, le=2_000_000)
    pdf_min_text_chars: int = Field(default=20, ge=0, le=10_000)
    openai_api_key: str | None = None
    openai_model: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    ai_timeout_seconds: float = Field(default=120, gt=0)
    ocr_render_dpi: int = Field(default=150, gt=0, le=300)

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
            if self.storage_backend != "r2":
                raise ValueError("STORAGE_BACKEND must be r2 in production.")

        if self.storage_backend == "r2":
            missing = [
                name
                for name, value in {
                    "R2_ACCOUNT_ID": self.r2_account_id,
                    "R2_ACCESS_KEY_ID": self.r2_access_key_id,
                    "R2_SECRET_ACCESS_KEY": self.r2_secret_access_key,
                    "R2_BUCKET": self.r2_bucket,
                }.items()
                if not value
            ]
            if missing:
                raise ValueError(f"R2 storage requires: {', '.join(missing)}.")

        if self.email_provider == "smtp":
            missing = [
                name
                for name, value in {
                    "SMTP_HOST": self.smtp_host,
                    "SMTP_FROM or EMAIL_FROM": self.smtp_from or self.email_from,
                }.items()
                if not value
            ]
            if missing:
                raise ValueError(f"SMTP email requires: {', '.join(missing)}.")

        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached settings for the running process."""
    return Settings()
