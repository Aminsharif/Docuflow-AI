"""End-to-end failure scenario tests for the outbox and callback pipeline."""

import base64
import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.errors import AppError
from app.integrations.crypto import IntegrationCrypto
from app.models import (
    Document,
    Integration,
    Organization,
    OutboxEvent,
    User,
    WorkflowExecution,
)
from app.services.callbacks import WorkflowCallbackService
from app.services.outbox import OutboxDispatcher

KEY = base64.urlsafe_b64encode(b"f" * 32).decode("ascii")
SECRET = "failure-suite-signing-secret"
WEBHOOK = "https://n8n.example.com/webhook/failure-suite"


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
        "outbox_max_attempts": 3,
        "outbox_retry_base_seconds": 1,
        "outbox_retry_max_seconds": 1,
        "outbox_lease_seconds": 60,
    }
    return Settings(**{**values, **overrides})  # type: ignore[arg-type]


async def _seed(
    factory: async_sessionmaker[AsyncSession],
    *,
    event_status: str = "pending",
    execution_status: str | None = None,
    execution_attempt: int = 1,
) -> dict[str, uuid.UUID]:
    async with factory() as session:
        user = User(
            email=f"failure-{uuid.uuid4().hex[:8]}@example.com",
            password_hash="not-a-real-hash",
            display_name="Failure Tester",
        )
        organization = Organization(
            name="Failure Org",
            slug=f"failure-{uuid.uuid4().hex[:8]}",
        )
        session.add_all([user, organization])
        await session.flush()

        document = Document(
            organization_id=organization.id,
            uploaded_by=user.id,
            storage_key=uuid.uuid4().hex,
            filename="invoice.pdf",
            mime_type="application/pdf",
            size_bytes=100,
            checksum="f" * 64,
            page_count=1,
            status="approved",
        )
        session.add(document)
        await session.flush()

        encrypted = IntegrationCrypto(KEY).encrypt(
            {"webhook_url": WEBHOOK, "signing_secret": SECRET}
        )
        integration = Integration(
            organization_id=organization.id,
            type="n8n",
            name="Failure integration",
            encrypted_config_reference=encrypted,
            status="active",
        )
        session.add(integration)
        await session.flush()

        event = OutboxEvent(
            organization_id=organization.id,
            aggregate_type="document",
            aggregate_id=document.id,
            event_type="document.approved",
            payload_json={
                "document_id": str(document.id),
                "document_version": 5,
                "invoice_version": 1,
                "decision": "approved",
                "vendor_name": "Demo Supplies Ltd",
                "total": "105.00",
            },
            status=event_status,
            attempts=0,
            available_at=datetime.now(UTC) - timedelta(seconds=1),
        )
        session.add(event)
        await session.flush()

        execution_id: uuid.UUID | None = None
        if execution_status is not None:
            execution = WorkflowExecution(
                organization_id=organization.id,
                outbox_event_id=event.id,
                integration_id=integration.id,
                status=execution_status,
                attempt=execution_attempt,
                started_at=datetime.now(UTC),
            )
            session.add(execution)
            await session.flush()
            execution_id = execution.id

        await session.commit()
        return {
            "organization_id": organization.id,
            "document_id": document.id,
            "integration_id": integration.id,
            "event_id": event.id,
            "execution_id": execution_id,
        }


async def _load(
    factory: async_sessionmaker[AsyncSession],
    ids: dict[str, uuid.UUID],
) -> tuple[OutboxEvent, WorkflowExecution | None, Document]:
    async with factory() as session:
        event = await session.get(OutboxEvent, ids["event_id"])
        if ids["execution_id"]:
            execution = await session.get(WorkflowExecution, ids["execution_id"])
        else:
            execution = await session.scalar(
                select(WorkflowExecution).where(
                    WorkflowExecution.outbox_event_id == ids["event_id"]
                )
            )
        document = await session.get(Document, ids["document_id"])
        assert event is not None
        assert document is not None
        return event, execution, document


def _callback(
    ids: dict[str, uuid.UUID],
    *,
    status: str = "succeeded",
    timestamp: int | None = None,
    secret: str = SECRET,
) -> tuple[bytes, dict[str, str]]:
    body = json.dumps(
        {
            "execution_id": str(ids["execution_id"]),
            "event_id": str(ids["event_id"]),
            "integration_id": str(ids["integration_id"]),
            "attempt": 1,
            "status": status,
            "summary": {"message": "failure suite"},
        },
        separators=(",", ":"),
    ).encode("utf-8")
    resolved = timestamp or int(datetime.now(UTC).timestamp())
    signature = hmac.new(
        secret.encode("utf-8"),
        b"v1." + str(resolved).encode("ascii") + b"." + body,
        hashlib.sha256,
    ).hexdigest()
    return body, {
        "X-DocuFlow-Callback-Timestamp": str(resolved),
        "X-DocuFlow-Callback-Signature": f"v1={signature}",
    }


async def test_duplicate_dispatch_does_not_send_twice(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(session_factory)
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"ok": True})

    dispatcher = OutboxDispatcher(
        session_factory,
        _settings(),
        worker_id="failure-worker",
        transport=httpx.MockTransport(handler),
    )

    assert await dispatcher.run_once() is True
    assert await dispatcher.run_once() is False

    event, execution, document = await _load(session_factory, ids)
    assert calls == 1
    assert event.status == "dispatched"
    assert event.attempts == 1
    assert execution is not None
    assert execution.status == "running"
    assert document.status == "approved"


async def test_4xx_is_terminal_and_not_retried(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(session_factory)
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, json={"error": "bad request"})

    dispatcher = OutboxDispatcher(
        session_factory,
        _settings(),
        worker_id="failure-worker",
        transport=httpx.MockTransport(handler),
    )

    assert await dispatcher.run_once() is True
    assert await dispatcher.run_once() is False

    event, execution, document = await _load(session_factory, ids)
    assert calls == 1
    assert event.status == "failed"
    assert event.attempts == 1
    assert execution is not None
    assert execution.status == "failed"
    assert document.status == "approved"


async def test_5xx_retries_then_succeeds(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(session_factory)
    responses = [503, 200]
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(responses.pop(0), json={})

    dispatcher = OutboxDispatcher(
        session_factory,
        _settings(),
        worker_id="failure-worker",
        transport=httpx.MockTransport(handler),
    )

    await dispatcher.run_once()
    event, execution, document = await _load(session_factory, ids)
    assert event.status == "pending"
    assert event.attempts == 1
    assert execution is not None
    assert execution.status == "retry_scheduled"
    assert document.status == "approved"

    await dispatcher.run_once(datetime.now(UTC) + timedelta(seconds=2))
    event, execution, document = await _load(session_factory, ids)
    assert calls == 2
    assert event.status == "dispatched"
    assert event.attempts == 2
    assert execution is not None
    assert execution.status == "running"
    assert document.status == "approved"


async def test_exhausted_retries_become_dead_letter(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(session_factory)
    dispatcher = OutboxDispatcher(
        session_factory,
        _settings(outbox_max_attempts=1),
        worker_id="failure-worker",
        transport=httpx.MockTransport(lambda request: httpx.Response(503, json={})),
    )

    await dispatcher.run_once()

    event, execution, document = await _load(session_factory, ids)
    assert event.status == "dead_letter"
    assert event.attempts == 1
    assert (event.last_error or "").startswith("Retries exhausted:")
    assert execution is not None
    assert execution.status == "failed"
    assert document.status == "approved"
    assert await dispatcher.run_once() is False


async def test_invalid_signature_is_rejected_without_state_change(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(
        session_factory,
        event_status="dispatched",
        execution_status="running",
    )
    body, headers = _callback(ids, secret="wrong-secret")

    async with session_factory() as session:
        with pytest.raises(AppError) as caught:
            await WorkflowCallbackService(session, _settings()).handle(
                body,
                timestamp=headers["X-DocuFlow-Callback-Timestamp"],
                signature=headers["X-DocuFlow-Callback-Signature"],
            )

    assert caught.value.status_code == 401
    _, execution, document = await _load(session_factory, ids)
    assert execution is not None
    assert execution.status == "running"
    assert document.status == "approved"


async def test_replayed_timestamp_is_rejected(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(
        session_factory,
        event_status="dispatched",
        execution_status="running",
    )
    body, headers = _callback(
        ids,
        timestamp=int(datetime.now(UTC).timestamp()) - 301,
    )

    async with session_factory() as session:
        with pytest.raises(AppError) as caught:
            await WorkflowCallbackService(session, _settings()).handle(
                body,
                timestamp=headers["X-DocuFlow-Callback-Timestamp"],
                signature=headers["X-DocuFlow-Callback-Signature"],
            )

    assert caught.value.status_code == 401
    _, execution, document = await _load(session_factory, ids)
    assert execution is not None
    assert execution.status == "running"
    assert document.status == "approved"


async def test_duplicate_callback_replay_is_idempotent(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(
        session_factory,
        event_status="dispatched",
        execution_status="running",
    )
    body, headers = _callback(ids)

    async with session_factory() as session:
        service = WorkflowCallbackService(session, _settings())
        first = await service.handle(
            body,
            timestamp=headers["X-DocuFlow-Callback-Timestamp"],
            signature=headers["X-DocuFlow-Callback-Signature"],
        )
        second = await service.handle(
            body,
            timestamp=headers["X-DocuFlow-Callback-Timestamp"],
            signature=headers["X-DocuFlow-Callback-Signature"],
        )

    assert first.status == "succeeded"
    assert second.status == "succeeded"
    _, execution, document = await _load(session_factory, ids)
    assert execution is not None
    assert execution.status == "succeeded"
    assert document.status == "approved"


async def test_callback_after_failure_cannot_resurrect_execution(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(
        session_factory,
        event_status="failed",
        execution_status="failed",
    )
    body, headers = _callback(ids, status="succeeded")

    async with session_factory() as session:
        with pytest.raises(AppError) as caught:
            await WorkflowCallbackService(session, _settings()).handle(
                body,
                timestamp=headers["X-DocuFlow-Callback-Timestamp"],
                signature=headers["X-DocuFlow-Callback-Signature"],
            )

    assert caught.value.status_code == 409
    _, execution, document = await _load(session_factory, ids)
    assert execution is not None
    assert execution.status == "failed"
    assert document.status == "approved"


async def test_timed_out_callback_preserves_approval(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(
        session_factory,
        event_status="dispatched",
        execution_status="running",
    )
    body, headers = _callback(ids, status="timed_out")

    async with session_factory() as session:
        execution = await WorkflowCallbackService(session, _settings()).handle(
            body,
            timestamp=headers["X-DocuFlow-Callback-Timestamp"],
            signature=headers["X-DocuFlow-Callback-Signature"],
        )
        assert execution.status == "timed_out"
        assert execution.finished_at is not None

    _, execution, document = await _load(session_factory, ids)
    assert execution is not None
    assert execution.status == "timed_out"
    assert document.status == "approved"
