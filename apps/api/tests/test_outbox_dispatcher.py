"""Outbox dispatcher tests."""

import base64
import hashlib
import hmac
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.integrations.crypto import IntegrationCrypto
from app.models import Integration, Organization, OutboxEvent, WorkflowExecution
from app.services.callbacks import WorkflowCallbackService
from app.services.outbox import OutboxDispatcher, build_envelope

KEY = base64.urlsafe_b64encode(b"o" * 32).decode("ascii")
SECRET = "outbox-signing-secret"
WEBHOOK = "https://n8n.example.com/webhook/dispatch-token"


@pytest.fixture(autouse=True)
async def clean_tables(
    test_database_url: str,
    migrated_database: None,
) -> None:
    yield
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("TRUNCATE TABLE organizations RESTART IDENTITY CASCADE"))
    finally:
        await engine.dispose()


@pytest.fixture
async def session_factory(
    test_database_url: str,
    migrated_database: None,
) -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        yield factory
    finally:
        await engine.dispose()


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": "test",
        "integration_encryption_key": KEY,
        "outbox_dispatch_timeout_seconds": 5,
        "outbox_max_attempts": 5,
        "outbox_retry_base_seconds": 1,
        "outbox_retry_max_seconds": 1,
        "outbox_lease_seconds": 60,
    }
    return Settings(**{**values, **overrides})  # type: ignore[arg-type]


async def _execution(
    factory: async_sessionmaker[AsyncSession],
    event_id: uuid.UUID,
) -> WorkflowExecution | None:
    async with factory() as session:
        return await session.scalar(
            select(WorkflowExecution).where(WorkflowExecution.outbox_event_id == event_id)
        )


async def _seed(
    factory: async_sessionmaker[AsyncSession],
    *,
    integration_status: str = "active",
    payload: dict[str, Any] | None = None,
) -> tuple[uuid.UUID, uuid.UUID]:
    async with factory() as session:
        organization = Organization(
            name="Outbox Org",
            slug=f"outbox-{uuid.uuid4().hex[:8]}",
        )
        session.add(organization)
        await session.flush()

        encrypted = IntegrationCrypto(KEY).encrypt(
            {"webhook_url": WEBHOOK, "signing_secret": SECRET}
        )
        session.add(
            Integration(
                organization_id=organization.id,
                type="n8n",
                name="Sandbox",
                encrypted_config_reference=encrypted,
                status=integration_status,
            )
        )
        event = OutboxEvent(
            organization_id=organization.id,
            aggregate_type="document",
            aggregate_id=uuid.uuid4(),
            event_type="document.approved",
            payload_json=payload
            or {
                "document_id": "doc-1",
                "document_version": 5,
                "invoice_version": 1,
                "decision": "approved",
                "actor_user_id": "user-1",
                "comment": "Looks good",
                "invoice_number": "DEMO-1",
                "vendor_name": "Demo Supplies Ltd",
                "currency": "USD",
                "total": "105.00",
                "unexpected": "must not be sent",
            },
            status="pending",
            available_at=datetime.now(UTC) - timedelta(seconds=1),
        )
        session.add(event)
        await session.commit()
        return organization.id, event.id


async def test_dispatches_allowlisted_envelope(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, event_id = await _seed(session_factory)
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = request.read().decode("utf-8")
        seen["headers"] = dict(request.headers)
        return httpx.Response(200, json={"ok": True})

    dispatcher = OutboxDispatcher(
        session_factory,
        _settings(),
        worker_id="dispatch-test",
        transport=httpx.MockTransport(handler),
    )

    assert await dispatcher.run_once() is True

    assert seen["url"] == WEBHOOK
    assert seen["headers"]["x-docuflow-event-id"] == str(event_id)
    timestamp = seen["headers"]["x-docuflow-timestamp"]
    expected_signature = hmac.new(
        SECRET.encode("utf-8"),
        b"v1." + timestamp.encode("ascii") + b"." + seen["body"].encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    assert seen["headers"]["x-docuflow-signature"] == f"v1={expected_signature}"
    assert seen["headers"]["x-docuflow-trace-id"] == str(event_id)
    body = json.loads(seen["body"])
    assert set(body) == {
        "event_id",
        "event_type",
        "occurred_at",
        "organization_id",
        "aggregate",
        "data",
        "trace_id",
    }
    assert body["event_id"] == str(event_id)
    assert body["event_type"] == "document.approved"
    assert body["aggregate"]["type"] == "document"
    assert body["aggregate"]["version"] == 5
    assert body["data"] == {
        "document_id": "doc-1",
        "document_version": 5,
        "invoice_version": 1,
        "decision": "approved",
        "actor_user_id": "user-1",
        "comment": "Looks good",
        "invoice_number": "DEMO-1",
        "vendor_name": "Demo Supplies Ltd",
        "currency": "USD",
        "total": "105.00",
        "attempt": 1,
        "execution_id": body["data"]["execution_id"],
        "integration_id": body["data"]["integration_id"],
    }
    assert uuid.UUID(body["data"]["execution_id"])
    assert uuid.UUID(body["data"]["integration_id"])
    assert "unexpected" not in body["data"]

    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        assert stored.status == "dispatched"
        assert stored.attempts == 1
        assert stored.locked_at is None
        assert stored.locked_by is None
        assert stored.last_error is None
        execution = await session.scalar(
            select(WorkflowExecution).where(WorkflowExecution.outbox_event_id == event_id)
        )
        assert execution is not None
        assert execution.status == "running"
        assert execution.attempt == 1
        assert execution.started_at is not None


async def test_no_active_integration_marks_failed(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, event_id = await _seed(session_factory, integration_status="unverified")
    dispatcher = OutboxDispatcher(session_factory, _settings(), worker_id="dispatch-test")

    assert await dispatcher.run_once() is True

    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        assert stored.status == "failed"
        assert stored.attempts == 1
        assert stored.last_error == "No active n8n integration is configured."
    execution = await _execution(session_factory, event_id)
    assert execution is not None
    assert execution.status == "failed"
    assert execution.integration_id is None


async def test_http_5xx_schedules_retry_without_secret(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, event_id = await _seed(session_factory)
    dispatcher = OutboxDispatcher(
        session_factory,
        _settings(),
        worker_id="dispatch-test",
        transport=httpx.MockTransport(lambda request: httpx.Response(503, json={"error": "down"})),
    )
    before = datetime.now(UTC)

    await dispatcher.run_once()

    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        assert stored.status == "pending"
        assert stored.attempts == 1
        assert stored.last_error == "Endpoint returned HTTP 503."
        assert stored.available_at > before
        assert stored.locked_at is None
        assert SECRET not in (stored.last_error or "")
        assert "dispatch-token" not in (stored.last_error or "")
    execution = await _execution(session_factory, event_id)
    assert execution is not None
    assert execution.status == "retry_scheduled"


async def test_network_failure_schedules_retry(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, event_id = await _seed(session_factory)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    dispatcher = OutboxDispatcher(
        session_factory,
        _settings(),
        worker_id="dispatch-test",
        transport=httpx.MockTransport(handler),
    )

    await dispatcher.run_once()

    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        assert stored.status == "pending"
        assert stored.attempts == 1
        assert stored.last_error == "The integration endpoint could not be reached."
    execution = await _execution(session_factory, event_id)
    assert execution is not None
    assert execution.status == "retry_scheduled"


async def test_retry_then_success(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, event_id = await _seed(session_factory)
    responses = [503, 200]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(responses.pop(0), json={})

    dispatcher = OutboxDispatcher(
        session_factory,
        _settings(),
        worker_id="dispatch-test",
        transport=httpx.MockTransport(handler),
    )

    await dispatcher.run_once()
    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        assert stored.status == "pending"

    await dispatcher.run_once(datetime.now(UTC) + timedelta(seconds=2))
    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        assert stored.status == "dispatched"
        assert stored.attempts == 2
        assert stored.last_error is None
    execution = await _execution(session_factory, event_id)
    assert execution is not None
    assert execution.status == "running"
    assert execution.attempt == 2


async def test_manual_retry_does_not_reset_execution_attempt(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, event_id = await _seed(session_factory)
    responses = [503, 200]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(responses.pop(0), json={})

    dispatcher = OutboxDispatcher(
        session_factory,
        _settings(),
        worker_id="dispatch-test",
        transport=httpx.MockTransport(handler),
    )

    assert await dispatcher.run_once() is True
    async with session_factory() as session:
        event = await session.get(OutboxEvent, event_id)
        execution = await session.scalar(
            select(WorkflowExecution).where(WorkflowExecution.outbox_event_id == event_id)
        )
        assert event is not None
        assert execution is not None
        # Mirror the manual retry endpoint: grant a fresh delivery budget
        # without erasing the delivery-attempt identity.
        event.status = "pending"
        event.attempts = 0
        event.available_at = datetime.now(UTC)
        event.locked_at = None
        event.locked_by = None
        event.last_error = None
        execution.status = "retry_scheduled"
        await session.commit()

    assert await dispatcher.run_once(datetime.now(UTC) + timedelta(seconds=2)) is True

    execution = await _execution(session_factory, event_id)
    assert execution is not None
    assert execution.attempt == 2


async def test_callback_during_dispatch_keeps_terminal_outcome(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, event_id = await _seed(session_factory)
    seen: dict[str, Any] = {}

    class CallbackTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            envelope = json.loads(request.content)
            callback_body = json.dumps(
                {
                    "execution_id": envelope["data"]["execution_id"],
                    "event_id": envelope["event_id"],
                    "integration_id": envelope["data"]["integration_id"],
                    "attempt": envelope["data"]["attempt"],
                    "status": "succeeded",
                    "summary": {"message": "callback during dispatch"},
                },
                separators=(",", ":"),
            ).encode("utf-8")
            timestamp = str(int(datetime.now(UTC).timestamp()))
            signature = hmac.new(
                SECRET.encode("utf-8"),
                b"v1." + timestamp.encode("ascii") + b"." + callback_body,
                hashlib.sha256,
            ).hexdigest()

            async with session_factory() as session:
                # Fail fast if the dispatcher still holds the execution row lock
                # while it is waiting for the webhook response.
                await session.execute(text("SET LOCAL lock_timeout = '500ms'"))
                execution = await WorkflowCallbackService(session, _settings()).handle(
                    callback_body,
                    timestamp=timestamp,
                    signature=f"v1={signature}",
                )
                seen["callback_status"] = execution.status

            return httpx.Response(200, json={"ok": True})

    dispatcher = OutboxDispatcher(
        session_factory,
        _settings(),
        worker_id="dispatch-test",
        transport=CallbackTransport(),
    )

    assert await dispatcher.run_once() is True

    assert seen["callback_status"] == "succeeded"
    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        assert stored.status == "dispatched"
        assert stored.attempts == 1
    execution = await _execution(session_factory, event_id)
    assert execution is not None
    assert execution.status == "succeeded"
    assert execution.finished_at is not None
    assert execution.response_summary == {"message": "callback during dispatch"}


async def test_4xx_is_terminal(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, event_id = await _seed(session_factory)
    dispatcher = OutboxDispatcher(
        session_factory,
        _settings(),
        worker_id="dispatch-test",
        transport=httpx.MockTransport(lambda request: httpx.Response(400, json={})),
    )

    await dispatcher.run_once()

    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        assert stored.status == "failed"
        assert stored.attempts == 1
        assert stored.last_error == "Endpoint returned HTTP 400."
    execution = await _execution(session_factory, event_id)
    assert execution is not None
    assert execution.status == "failed"
    assert execution.finished_at is not None


async def test_429_is_retried(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, event_id = await _seed(session_factory)
    dispatcher = OutboxDispatcher(
        session_factory,
        _settings(),
        worker_id="dispatch-test",
        transport=httpx.MockTransport(lambda request: httpx.Response(429, json={})),
    )

    await dispatcher.run_once()

    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        assert stored.status == "pending"
        assert stored.attempts == 1


async def test_exhausted_retries_dead_letter(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, event_id = await _seed(session_factory)
    dispatcher = OutboxDispatcher(
        session_factory,
        _settings(outbox_max_attempts=1),
        worker_id="dispatch-test",
        transport=httpx.MockTransport(lambda request: httpx.Response(500, json={})),
    )

    await dispatcher.run_once()

    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        assert stored.status == "dead_letter"
        assert stored.attempts == 1
        assert (stored.last_error or "").startswith("Retries exhausted:")
    execution = await _execution(session_factory, event_id)
    assert execution is not None
    assert execution.status == "failed"


async def test_expired_claim_is_reclaimed(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, event_id = await _seed(session_factory)
    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        stored.status = "dispatching"
        stored.attempts = 1
        stored.locked_at = datetime.now(UTC) - timedelta(minutes=5)
        stored.locked_by = "dead-worker"
        await session.commit()

    dispatcher = OutboxDispatcher(session_factory, _settings(), worker_id="dispatch-test")

    assert await dispatcher.reclaim_expired(datetime.now(UTC)) == 1

    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        assert stored.status == "pending"
        assert stored.locked_at is None
        assert stored.locked_by is None
        assert stored.last_error == "lease_expired"


async def test_expired_exhausted_claim_goes_dead_letter(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, event_id = await _seed(session_factory)
    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        stored.status = "dispatching"
        stored.attempts = 5
        stored.locked_at = datetime.now(UTC) - timedelta(minutes=10)
        stored.locked_by = "dead-worker"
        await session.commit()

    dispatcher = OutboxDispatcher(session_factory, _settings(), worker_id="dispatch-test")

    assert await dispatcher.reclaim_expired(datetime.now(UTC)) == 1

    async with session_factory() as session:
        stored = await session.get(OutboxEvent, event_id)
        assert stored is not None
        assert stored.status == "dead_letter"
        assert stored.last_error == "lease_expired"


async def test_run_once_returns_false_without_events(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    dispatcher = OutboxDispatcher(session_factory, _settings())

    assert await dispatcher.run_once() is False


def test_envelope_converts_decimals_and_dates() -> None:
    event = OutboxEvent(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        aggregate_type="document",
        aggregate_id=uuid.uuid4(),
        event_type="document.approved",
        payload_json={
            "document_version": 2,
            "total": Decimal("105.5000"),
            "invoice_date": date(2026, 1, 15),
            "comment": "ok",
        },
        created_at=datetime(2026, 12, 10, tzinfo=UTC),
    )

    envelope = build_envelope(event)

    assert envelope["data"]["total"] == "105.50"
    assert envelope["data"]["invoice_date"] == "2026-01-15"
    assert envelope["aggregate"]["version"] == 2
    assert envelope["occurred_at"] == "2026-12-10T00:00:00+00:00"
