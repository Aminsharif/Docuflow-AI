"""Structured JSON logging with request correlation.

Only allow-listed extra fields are serialized so that accidental calls such as
``logger.info(..., extra={"token": value})`` do not leak secrets into logs.
"""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from app.core.config import Settings
from app.core.context import get_request_id

_ALLOWED_EXTRA = {
    "request_id",
    "method",
    "path",
    "status_code",
    "duration_ms",
    "version",
    "error_code",
    "exception_type",
    "job_id",
    "job_type",
    "attempts",
    "job_count",
}


class JsonFormatter(logging.Formatter):
    """Minimal, allow-listed JSON formatter."""

    def __init__(self, *, environment: str) -> None:
        super().__init__()
        self.environment = environment

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "service": "api",
            "environment": self.environment,
        }

        record_request_id = getattr(record, "request_id", None)
        request_id = record_request_id if isinstance(record_request_id, str) else get_request_id()
        if request_id:
            payload["request_id"] = request_id

        for key in _ALLOWED_EXTRA - {"request_id"}:
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(settings: Settings) -> None:
    """Install the JSON handler once and apply the configured level."""
    root = logging.getLogger()
    root.setLevel(settings.log_level)
    # httpx logs full request URLs at INFO; integration webhook paths can carry tokens.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if not any(isinstance(handler.formatter, JsonFormatter) for handler in root.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter(environment=settings.app_env))
        root.addHandler(handler)
