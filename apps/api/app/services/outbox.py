"""Durable outbox dispatcher for approved/rejected invoice events."""

import logging
import socket
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.domain.outbox import (
    OUTBOX_DISPATCHED,
    OUTBOX_DISPATCHING,
    OUTBOX_FAILED,
    OUTBOX_PENDING,
)
from app.integrations.crypto import IntegrationCrypto, IntegrationCryptoError
from app.models import Integration, OutboxEvent
from app.validation import format_decimal

logger = logging.getLogger(__name__)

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
    }
)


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
        event = await self._claim(now)
        if event is None:
            return False
        await self._dispatch(event)
        return True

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

    async def _dispatch(self, event: OutboxEvent) -> None:
        async with self._session_factory() as session:
            stored = await session.get(OutboxEvent, event.id, with_for_update=True)
            if stored is None or stored.status != OUTBOX_DISPATCHING:
                return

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
                await self._finish(
                    session,
                    stored,
                    status=OUTBOX_FAILED,
                    error="No active n8n integration is configured.",
                )
                return

            try:
                config = self._decrypt(integration)
                webhook_url = str(config.get("webhook_url", ""))
                if not webhook_url.startswith(("http://", "https://")):
                    raise IntegrationCryptoError("Invalid webhook URL.")
            except IntegrationCryptoError:
                await self._finish(
                    session,
                    stored,
                    status=OUTBOX_FAILED,
                    error="The integration configuration is unavailable.",
                )
                return

            envelope = build_envelope(stored)
            try:
                async with httpx.AsyncClient(
                    timeout=self._settings.outbox_dispatch_timeout_seconds,
                    follow_redirects=False,
                    transport=self._transport,
                ) as client:
                    response = await client.post(
                        webhook_url,
                        json=envelope,
                        headers={
                            "X-DocuFlow-Event-Id": str(stored.id),
                            "X-DocuFlow-Event-Type": stored.event_type,
                            "User-Agent": "DocuFlow-Outbox/1.0",
                        },
                    )
            except httpx.HTTPError:
                await self._finish(
                    session,
                    stored,
                    status=OUTBOX_FAILED,
                    error="The integration endpoint could not be reached.",
                )
                return

            if 200 <= response.status_code < 300:
                await self._finish(session, stored, status=OUTBOX_DISPATCHED, error=None)
            else:
                await self._finish(
                    session,
                    stored,
                    status=OUTBOX_FAILED,
                    error=f"Endpoint returned HTTP {response.status_code}.",
                )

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


def build_envelope(event: OutboxEvent) -> dict[str, Any]:
    payload = event.payload_json or {}
    data = {
        key: _json_safe(payload[key])
        for key in _ALLOWED_DATA
        if key in payload and payload[key] is not None
    }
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
