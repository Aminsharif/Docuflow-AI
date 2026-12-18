"""Durable outbox dispatcher for approved/rejected invoice events."""

import hashlib
import hmac
import json
import logging
import socket
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.domain.outbox import (
    OUTBOX_DEAD_LETTER,
    OUTBOX_DISPATCHED,
    OUTBOX_DISPATCHING,
    OUTBOX_FAILED,
    OUTBOX_PENDING,
)
from app.domain.workflows import TERMINAL_WORKFLOW_STATUSES
from app.integrations.crypto import IntegrationCrypto, IntegrationCryptoError
from app.jobs.queue import compute_retry_delay
from app.models import Integration, Organization, OutboxEvent, WorkflowExecution
from app.validation import format_decimal

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS_CODES = frozenset({408, 425, 429})

_ALLOWED_DATA = frozenset(
    {
        "document_id",
        "document_version",
        "invoice_version",
        "decision",
        "actor_user_id",
        "comment",
        "invoice_number",
        "vendor_name",
        "currency",
        "total",
        "invoice_date",
        "due_date",
        "execution_id",
        "integration_id",
        "attempt",
        "error_code",
    }
)


@dataclass(frozen=True)
class _PreparedDispatch:
    event_id: uuid.UUID
    event_type: str
    integration_id: uuid.UUID
    webhook_url: str
    body: bytes
    timestamp: str
    signature: str
    trace_id: str


class OutboxDispatcher:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        *,
        worker_id: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._worker_id = worker_id or f"{socket.gethostname()}:{uuid.uuid4().hex[:8]}"
        self._transport = transport

    async def run_once(self, now: datetime | None = None) -> bool:
        current = now or datetime.now(UTC)
        await self.reclaim_expired(current)
        event = await self._claim(current)
        if event is None:
            return False
        await self._dispatch(event, current)
        return True

    async def reclaim_expired(self, now: datetime | None = None) -> int:
        current = now or datetime.now(UTC)
        cutoff = current - timedelta(seconds=self._settings.outbox_lease_seconds)
        base_filter = (
            OutboxEvent.status == OUTBOX_DISPATCHING,
            OutboxEvent.locked_at.is_not(None),
            OutboxEvent.locked_at < cutoff,
        )
        async with self._session_factory() as session:
            exhausted = await session.execute(
                update(OutboxEvent)
                .where(*base_filter, OutboxEvent.attempts >= self._settings.outbox_max_attempts)
                .values(
                    status=OUTBOX_DEAD_LETTER,
                    locked_at=None,
                    locked_by=None,
                    last_error="lease_expired",
                )
            )
            recovered = await session.execute(
                update(OutboxEvent)
                .where(*base_filter, OutboxEvent.attempts < self._settings.outbox_max_attempts)
                .values(
                    status=OUTBOX_PENDING,
                    available_at=current,
                    locked_at=None,
                    locked_by=None,
                    last_error="lease_expired",
                )
            )
            await session.commit()
        reclaimed = int(getattr(exhausted, "rowcount", 0) or 0) + int(
            getattr(recovered, "rowcount", 0) or 0
        )
        if reclaimed:
            logger.warning(
                "outbox_events_reclaimed",
                extra={"job_count": reclaimed},
            )
        return reclaimed

    async def _claim(self, now: datetime | None = None) -> OutboxEvent | None:
        current = now or datetime.now(UTC)
        async with self._session_factory() as session:
            event = await session.scalar(
                select(OutboxEvent)
                .where(
                    OutboxEvent.status == OUTBOX_PENDING,
                    OutboxEvent.available_at <= current,
                )
                .order_by(OutboxEvent.available_at, OutboxEvent.created_at, OutboxEvent.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if event is None:
                return None
            event.status = OUTBOX_DISPATCHING
            event.attempts += 1
            event.locked_at = current
            event.locked_by = self._worker_id
            event.last_error = None
            await session.commit()
            await session.refresh(event)
            return event

    async def _dispatch(self, event: OutboxEvent, now: datetime) -> None:
        prepared = await self._prepare_dispatch(event, now)
        if prepared is None:
            return

        response: httpx.Response | None = None
        try:
            async with httpx.AsyncClient(
                timeout=self._settings.outbox_dispatch_timeout_seconds,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                response = await client.post(
                    prepared.webhook_url,
                    content=prepared.body,
                    headers={
                        "Content-Type": "application/json",
                        "X-DocuFlow-Event-Id": str(prepared.event_id),
                        "X-DocuFlow-Event-Type": prepared.event_type,
                        "X-DocuFlow-Timestamp": prepared.timestamp,
                        "X-DocuFlow-Signature": f"v1={prepared.signature}",
                        "X-DocuFlow-Trace-Id": prepared.trace_id,
                        "User-Agent": "DocuFlow-Outbox/1.0",
                    },
                )
        except httpx.HTTPError:
            response = None

        await self._settle_dispatch(
            prepared.event_id,
            prepared.integration_id,
            now,
            response=response,
        )

    async def _prepare_dispatch(
        self,
        event: OutboxEvent,
        now: datetime,
    ) -> _PreparedDispatch | None:
        async with self._session_factory() as session:
            stored = await session.get(OutboxEvent, event.id, with_for_update=True)
            if stored is None or stored.status != OUTBOX_DISPATCHING:
                return None

            organization = await session.get(Organization, stored.organization_id)
            if organization is not None and bool(organization.settings_json.get("demo")):
                await self._record_execution(
                    session,
                    stored,
                    None,
                    status="succeeded",
                    now=now,
                    summary={
                        "sandbox": True,
                        "message": ("Simulated sandbox action. No external system was called."),
                    },
                )
                await self._finish(
                    session,
                    stored,
                    status=OUTBOX_DISPATCHED,
                    error=None,
                )
                return None

            integration = await session.scalar(
                select(Integration)
                .where(
                    Integration.organization_id == stored.organization_id,
                    Integration.type == "n8n",
                    Integration.status == "active",
                )
                .order_by(Integration.created_at.asc(), Integration.id.asc())
                .limit(1)
            )
            if integration is None:
                await self._record_execution(
                    session,
                    stored,
                    None,
                    status="failed",
                    now=now,
                    summary={"error": "No active n8n integration is configured."},
                )
                await self._finish(
                    session,
                    stored,
                    status=OUTBOX_FAILED,
                    error="No active n8n integration is configured.",
                )
                return None

            try:
                config = self._decrypt(integration)
                webhook_url = str(config.get("webhook_url", ""))
                signing_secret = config.get("signing_secret")
                if not webhook_url.startswith(("http://", "https://")):
                    raise IntegrationCryptoError("Invalid webhook URL.")
                if not isinstance(signing_secret, str) or not signing_secret:
                    raise IntegrationCryptoError("Missing signing secret.")
            except IntegrationCryptoError:
                await self._record_execution(
                    session,
                    stored,
                    integration.id,
                    status="failed",
                    now=now,
                    summary={"error": "The integration configuration is unavailable."},
                )
                await self._finish(
                    session,
                    stored,
                    status=OUTBOX_FAILED,
                    error="The integration configuration is unavailable.",
                )
                return None

            execution = await self._record_execution(
                session,
                stored,
                integration.id,
                status="dispatched",
                now=now,
                new_attempt=True,
            )
            if execution.status in TERMINAL_WORKFLOW_STATUSES:
                # A callback already completed this attempt before a worker retry.
                await self._finish(session, stored, status=OUTBOX_DISPATCHED, error=None)
                return None

            envelope = build_envelope(
                stored,
                extra_data={
                    "execution_id": str(execution.id),
                    "integration_id": str(integration.id),
                    "attempt": execution.attempt,
                },
            )
            body = json.dumps(
                envelope,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")
            timestamp = str(int(now.timestamp()))
            signature = _sign(signing_secret, timestamp, body)
            prepared = _PreparedDispatch(
                event_id=stored.id,
                event_type=stored.event_type,
                integration_id=integration.id,
                webhook_url=webhook_url,
                body=body,
                timestamp=timestamp,
                signature=signature,
                trace_id=str(envelope["trace_id"]),
            )
            # Commit before the outbound call so the callback can update the
            # execution without waiting on this transaction's row lock.
            await session.commit()
            return prepared

    async def _settle_dispatch(
        self,
        event_id: uuid.UUID,
        integration_id: uuid.UUID,
        now: datetime,
        *,
        response: httpx.Response | None,
    ) -> None:
        async with self._session_factory() as session:
            stored = await session.get(OutboxEvent, event_id, with_for_update=True)
            if stored is None or stored.status != OUTBOX_DISPATCHING:
                return

            execution = await session.scalar(
                select(WorkflowExecution)
                .where(WorkflowExecution.outbox_event_id == stored.id)
                .with_for_update()
            )
            terminal = execution is not None and execution.status in TERMINAL_WORKFLOW_STATUSES

            if response is None:
                if terminal:
                    await self._finish(session, stored, status=OUTBOX_DISPATCHED, error=None)
                else:
                    await self._retry_or_dead_letter(
                        session,
                        stored,
                        now=now,
                        error="The integration endpoint could not be reached.",
                        integration_id=integration_id,
                    )
                return

            if 200 <= response.status_code < 300:
                if not terminal:
                    await self._record_execution(
                        session,
                        stored,
                        integration_id,
                        status="running",
                        now=now,
                        summary={"dispatch": "accepted"},
                    )
                await self._finish(session, stored, status=OUTBOX_DISPATCHED, error=None)
            elif _is_retryable(response.status_code):
                if terminal:
                    await self._finish(session, stored, status=OUTBOX_DISPATCHED, error=None)
                else:
                    await self._retry_or_dead_letter(
                        session,
                        stored,
                        now=now,
                        error=f"Endpoint returned HTTP {response.status_code}.",
                        integration_id=integration_id,
                    )
            else:
                if terminal:
                    await self._finish(session, stored, status=OUTBOX_DISPATCHED, error=None)
                else:
                    await self._record_execution(
                        session,
                        stored,
                        integration_id,
                        status="failed",
                        now=now,
                        summary={"error": f"Endpoint returned HTTP {response.status_code}."},
                    )
                    await self._finish(
                        session,
                        stored,
                        status=OUTBOX_FAILED,
                        error=f"Endpoint returned HTTP {response.status_code}.",
                    )

    async def _retry_or_dead_letter(
        self,
        session: AsyncSession,
        event: OutboxEvent,
        *,
        now: datetime,
        error: str,
        integration_id: uuid.UUID | None,
    ) -> None:
        if event.attempts >= self._settings.outbox_max_attempts:
            message = f"Retries exhausted: {error}"
            await self._record_execution(
                session,
                event,
                integration_id,
                status="failed",
                now=now,
                summary={"error": message},
            )
            await self._finish(
                session,
                event,
                status=OUTBOX_DEAD_LETTER,
                error=message,
            )
            return
        delay = compute_retry_delay(
            event.attempts,
            base_seconds=self._settings.outbox_retry_base_seconds,
            max_seconds=self._settings.outbox_retry_max_seconds,
        )
        event.available_at = now + timedelta(seconds=delay)
        await self._record_execution(
            session,
            event,
            integration_id,
            status="retry_scheduled",
            now=now,
            summary={"error": error},
        )
        await self._finish(
            session,
            event,
            status=OUTBOX_PENDING,
            error=error,
        )

    async def _record_execution(
        self,
        session: AsyncSession,
        event: OutboxEvent,
        integration_id: uuid.UUID | None,
        *,
        status: str,
        now: datetime,
        summary: dict[str, Any] | None = None,
        new_attempt: bool = False,
    ) -> WorkflowExecution:
        execution = await session.scalar(
            select(WorkflowExecution)
            .where(WorkflowExecution.outbox_event_id == event.id)
            .with_for_update()
        )
        if execution is None:
            execution = WorkflowExecution(
                organization_id=event.organization_id,
                outbox_event_id=event.id,
                integration_id=integration_id,
                status=status,
                attempt=max(1, event.attempts),
                started_at=now,
            )
            session.add(execution)
            await session.flush()
        else:
            if execution.status in TERMINAL_WORKFLOW_STATUSES:
                # A callback outcome is authoritative; never downgrade it to
                # an in-flight or retry status.
                return execution
            execution.integration_id = integration_id
            if new_attempt:
                execution.attempt += 1
            if execution.started_at is None:
                execution.started_at = now
        execution.status = status
        if summary is not None:
            execution.response_summary = summary
        if status in TERMINAL_WORKFLOW_STATUSES:
            execution.finished_at = now
        return execution

    async def _finish(
        self,
        session: AsyncSession,
        event: OutboxEvent,
        *,
        status: str,
        error: str | None,
    ) -> None:
        event.status = status
        event.locked_at = None
        event.locked_by = None
        event.last_error = error[:1000] if error else None
        await session.commit()
        logger.info(
            "outbox_event_finished",
            extra={"job_id": str(event.id), "job_type": event.event_type},
        )

    def _decrypt(self, integration: Integration) -> dict[str, Any]:
        if not self._settings.integration_encryption_key:
            raise IntegrationCryptoError("Integration encryption is not configured.")
        try:
            crypto = IntegrationCrypto(self._settings.integration_encryption_key)
        except IntegrationCryptoError as exc:
            raise IntegrationCryptoError("Integration encryption is invalid.") from exc
        return crypto.decrypt(integration.encrypted_config_reference)


def _is_retryable(status_code: int) -> bool:
    return status_code >= 500 or status_code in _RETRYABLE_STATUS_CODES


def _sign(secret: str, timestamp: str, body: bytes) -> str:
    signing_input = b"v1." + timestamp.encode("ascii") + b"." + body
    return hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).hexdigest()


def build_envelope(
    event: OutboxEvent,
    *,
    extra_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = event.payload_json or {}
    data = {
        key: _json_safe(payload[key])
        for key in _ALLOWED_DATA
        if key in payload and payload[key] is not None
    }
    if extra_data:
        data.update(
            {
                key: _json_safe(value)
                for key, value in extra_data.items()
                if key in _ALLOWED_DATA and value is not None
            }
        )
    version = payload.get("document_version")
    return {
        "event_id": str(event.id),
        "event_type": event.event_type,
        "occurred_at": event.created_at.isoformat(),
        "organization_id": str(event.organization_id),
        "aggregate": {
            "type": event.aggregate_type,
            "id": str(event.aggregate_id),
            "version": version if isinstance(version, int) else None,
        },
        "data": data,
        "trace_id": str(event.id),
    }


def _json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format_decimal(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value
