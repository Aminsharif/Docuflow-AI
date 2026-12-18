"""Authenticated n8n workflow callbacks."""

import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.domain.workflows import TERMINAL_WORKFLOW_STATUSES
from app.integrations.crypto import IntegrationCrypto, IntegrationCryptoError
from app.models import Integration, WorkflowExecution
from app.schemas.callbacks import CALLBACK_STATUSES, WorkflowCallback

_ALLOWED_SUMMARY_KEYS = frozenset(
    {
        "message",
        "result",
        "workflow_id",
        "sandbox",
        "invoice_number",
        "vendor_name",
        "currency",
        "total",
        "decision",
        "document_id",
        "error_code",
    }
)
_MAX_SUMMARY_STRING = 500
_CALLBACK_REPLAY_WINDOW_SECONDS = 300


class WorkflowCallbackService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._db = session
        self._settings = settings

    async def handle(
        self,
        raw_body: bytes,
        *,
        timestamp: str | None,
        signature: str | None,
    ) -> WorkflowExecution:
        try:
            parsed = json.loads(raw_body)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise AppError(
                "invalid_callback",
                "The callback payload is invalid.",
                status_code=422,
            ) from exc
        if not isinstance(parsed, dict):
            raise AppError(
                "invalid_callback",
                "The callback payload is invalid.",
                status_code=422,
            )

        integration_id = _parse_uuid(parsed.get("integration_id"))
        integration = await self._db.get(Integration, integration_id) if integration_id else None
        if integration is None:
            raise _auth_error()

        secret = self._signing_secret(integration)
        if not _verify_signature(secret, timestamp, signature, raw_body):
            raise _auth_error()

        try:
            callback = WorkflowCallback.model_validate(parsed)
        except ValidationError as exc:
            raise AppError(
                "invalid_callback",
                "The callback payload is invalid.",
                status_code=422,
            ) from exc
        if callback.status not in CALLBACK_STATUSES:
            raise AppError(
                "invalid_callback",
                "The callback status is invalid.",
                status_code=422,
            )

        execution = await self._db.scalar(
            select(WorkflowExecution)
            .where(WorkflowExecution.id == callback.execution_id)
            .with_for_update()
        )
        if execution is None:
            raise AppError(
                "execution_not_found",
                "Workflow execution not found.",
                status_code=404,
            )
        if (
            execution.organization_id != integration.organization_id
            or execution.integration_id != integration.id
            or execution.outbox_event_id != callback.event_id
        ):
            raise AppError(
                "execution_not_found",
                "Workflow execution not found.",
                status_code=404,
            )

        if execution.attempt != callback.attempt:
            raise AppError(
                "stale_callback_attempt",
                "The callback belongs to a stale workflow attempt.",
                status_code=409,
                details={
                    "callback_attempt": callback.attempt,
                    "current_attempt": execution.attempt,
                },
            )
        if execution.status in {"pending", "retry_scheduled"}:
            raise AppError(
                "execution_conflict",
                "The workflow execution is waiting for a new dispatch attempt.",
                status_code=409,
            )
        if execution.status in TERMINAL_WORKFLOW_STATUSES:
            if execution.status == callback.status:
                return execution
            raise AppError(
                "execution_conflict",
                "The workflow execution already has a terminal outcome.",
                status_code=409,
            )

        execution.status = callback.status
        if callback.external_execution_id:
            execution.external_execution_id = callback.external_execution_id[:255]
        if callback.summary is not None:
            execution.response_summary = _sanitize_summary(callback.summary)
        if callback.status in TERMINAL_WORKFLOW_STATUSES:
            execution.finished_at = datetime.now(UTC)
        else:
            execution.finished_at = None
        await self._db.commit()
        await self._db.refresh(execution)
        return execution

    def _signing_secret(self, integration: Integration) -> str:
        if not self._settings.integration_encryption_key:
            raise _auth_error()
        try:
            crypto = IntegrationCrypto(self._settings.integration_encryption_key)
            config = crypto.decrypt(integration.encrypted_config_reference)
        except IntegrationCryptoError as exc:
            raise _auth_error() from exc
        secret = config.get("signing_secret")
        if not isinstance(secret, str) or not secret:
            raise _auth_error()
        return secret


def _auth_error() -> AppError:
    return AppError(
        "callback_auth_failed",
        "The callback could not be authenticated.",
        status_code=401,
    )


def _parse_uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def _verify_signature(
    secret: str,
    timestamp: str | None,
    signature: str | None,
    raw_body: bytes,
) -> bool:
    if not timestamp or not signature or not timestamp.isdigit():
        return False
    match = signature.strip()
    if not match.startswith("v1=") or len(match) != 67:
        return False
    try:
        received = bytes.fromhex(match[3:])
    except ValueError:
        return False
    if len(received) != 32:
        return False
    try:
        age = abs(int(datetime.now(UTC).timestamp()) - int(timestamp))
    except ValueError:
        return False
    if age > _CALLBACK_REPLAY_WINDOW_SECONDS:
        return False
    expected = hmac.new(
        secret.encode("utf-8"),
        b"v1." + timestamp.encode("ascii") + b"." + raw_body,
        hashlib.sha256,
    ).digest()
    return hmac.compare_digest(received, expected)


def _sanitize_summary(summary: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in summary.items():
        if key not in _ALLOWED_SUMMARY_KEYS:
            continue
        if isinstance(value, str):
            clean[key] = value[:_MAX_SUMMARY_STRING]
        elif isinstance(value, (bool, int, float)) or value is None:
            clean[key] = value
    return clean
