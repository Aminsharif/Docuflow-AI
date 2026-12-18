"""Authenticated workflow callback tests."""

import base64
import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from tests.helpers import client_for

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

KEY = base64.urlsafe_b64encode(b"c" * 32).decode("ascii")
SECRET = "callback-signing-secret"


def _settings() -> Settings:
    return Settings(app_env="test", integration_encryption_key=KEY)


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


async def _seed(
    factory: async_sessionmaker[AsyncSession],
    *,
    execution_status: str = "running",
    execution_attempt: int = 1,
) -> dict[str, uuid.UUID]:
    async with factory() as session:
        user = User(
            email=f"callback-{uuid.uuid4().hex[:8]}@example.com",
            password_hash="not-a-real-hash",
            display_name="Callback User",
        )
        organization = Organization(
            name="Callback Org",
            slug=f"callback-{uuid.uuid4().hex[:8]}",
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
            checksum="c" * 64,
            page_count=1,
            status="approved",
        )
        session.add(document)
        await session.flush()

        encrypted = IntegrationCrypto(KEY).encrypt(
            {
                "webhook_url": "https://n8n.example.com/webhook/token",
                "signing_secret": SECRET,
            }
        )
        integration = Integration(
            organization_id=organization.id,
            type="n8n",
            name="Callback integration",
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
            payload_json={"document_id": str(document.id)},
            status="dispatched",
        )
        session.add(event)
        await session.flush()

        execution = WorkflowExecution(
            organization_id=organization.id,
            outbox_event_id=event.id,
            integration_id=integration.id,
            status=execution_status,
            attempt=execution_attempt,
            started_at=datetime.now(UTC),
        )
        session.add(execution)
        await session.commit()
        return {
            "organization_id": organization.id,
            "document_id": document.id,
            "integration_id": integration.id,
            "event_id": event.id,
            "execution_id": execution.id,
        }


def _callback(
    ids: dict[str, uuid.UUID],
    *,
    status: str = "succeeded",
    summary: dict[str, object] | None = None,
    attempt: int | None = 1,
    sandbox: bool | None = None,
    simulated_action: str | None = None,
    timestamp: int | None = None,
    secret: str = SECRET,
) -> tuple[bytes, dict[str, str]]:
    payload: dict[str, object] = {
        "execution_id": str(ids["execution_id"]),
        "event_id": str(ids["event_id"]),
        "integration_id": str(ids["integration_id"]),
        "status": status,
        "external_execution_id": "n8n-exec-1",
        "summary": summary
        if summary is not None
        else {"message": "ok", "invoice_number": "DEMO-1", "secret": "drop-me"},
    }
    if attempt is not None:
        payload["attempt"] = attempt
    if sandbox is not None:
        payload["sandbox"] = sandbox
    if simulated_action is not None:
        payload["simulated_action"] = simulated_action
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    resolved_timestamp = timestamp or int(datetime.now(UTC).timestamp())
    signature = hmac.new(
        secret.encode("utf-8"),
        b"v1." + str(resolved_timestamp).encode("ascii") + b"." + body,
        hashlib.sha256,
    ).hexdigest()
    return body, {
        "X-DocuFlow-Callback-Timestamp": str(resolved_timestamp),
        "X-DocuFlow-Callback-Signature": f"v1={signature}",
    }


async def test_callback_updates_execution_without_touching_approval(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(session_factory)
    body, headers = _callback(ids)
    async with session_factory() as session:
        execution = await WorkflowCallbackService(session, _settings()).handle(
            body,
            timestamp=headers["X-DocuFlow-Callback-Timestamp"],
            signature=headers["X-DocuFlow-Callback-Signature"],
        )
        assert execution.status == "succeeded"
        assert execution.finished_at is not None
        assert execution.response_summary == {
            "message": "ok",
            "invoice_number": "DEMO-1",
        }
        document = await session.get(Document, ids["document_id"])
        assert document is not None
        assert document.status == "approved"


async def test_callback_replay_is_idempotent(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(session_factory)
    body, headers = _callback(ids)
    service = WorkflowCallbackService

    async with session_factory() as session:
        first = await service(session, _settings()).handle(
            body,
            timestamp=headers["X-DocuFlow-Callback-Timestamp"],
            signature=headers["X-DocuFlow-Callback-Signature"],
        )
        second = await service(session, _settings()).handle(
            body,
            timestamp=headers["X-DocuFlow-Callback-Timestamp"],
            signature=headers["X-DocuFlow-Callback-Signature"],
        )
        assert first.status == "succeeded"
        assert second.status == "succeeded"


async def test_callback_without_attempt_is_rejected(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(session_factory)
    body, headers = _callback(ids, attempt=None)

    async with session_factory() as session:
        with pytest.raises(AppError) as caught:
            await WorkflowCallbackService(session, _settings()).handle(
                body,
                timestamp=headers["X-DocuFlow-Callback-Timestamp"],
                signature=headers["X-DocuFlow-Callback-Signature"],
            )

    assert caught.value.status_code == 422
    assert caught.value.code == "invalid_callback"


async def test_sandbox_callback_fields_are_accepted(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(session_factory)
    body, headers = _callback(
        ids,
        summary={
            "document_id": str(ids["document_id"]),
            "error_code": "provider_not_configured",
        },
        sandbox=True,
        simulated_action="sandbox_processing_failure_notification",
    )

    async with session_factory() as session:
        execution = await WorkflowCallbackService(session, _settings()).handle(
            body,
            timestamp=headers["X-DocuFlow-Callback-Timestamp"],
            signature=headers["X-DocuFlow-Callback-Signature"],
        )

    assert execution.status == "succeeded"
    assert execution.response_summary == {
        "document_id": str(ids["document_id"]),
        "error_code": "provider_not_configured",
    }


async def test_stale_callback_attempt_is_rejected(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(session_factory, execution_attempt=2)
    body, headers = _callback(ids, attempt=1)

    async with session_factory() as session:
        with pytest.raises(AppError) as caught:
            await WorkflowCallbackService(session, _settings()).handle(
                body,
                timestamp=headers["X-DocuFlow-Callback-Timestamp"],
                signature=headers["X-DocuFlow-Callback-Signature"],
            )

    assert caught.value.status_code == 409
    assert caught.value.code == "stale_callback_attempt"


async def test_callback_is_rejected_while_retry_is_scheduled(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(
        session_factory,
        execution_status="retry_scheduled",
        execution_attempt=1,
    )
    body, headers = _callback(ids, attempt=1)

    async with session_factory() as session:
        with pytest.raises(AppError) as caught:
            await WorkflowCallbackService(session, _settings()).handle(
                body,
                timestamp=headers["X-DocuFlow-Callback-Timestamp"],
                signature=headers["X-DocuFlow-Callback-Signature"],
            )

    assert caught.value.status_code == 409
    assert caught.value.code == "execution_conflict"


async def test_conflicting_terminal_callback_is_rejected(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _seed(session_factory)
    success_body, success_headers = _callback(ids)
    failure_body, failure_headers = _callback(ids, status="failed")

    async with session_factory() as session:
        await WorkflowCallbackService(session, _settings()).handle(
            success_body,
            timestamp=success_headers["X-DocuFlow-Callback-Timestamp"],
            signature=success_headers["X-DocuFlow-Callback-Signature"],
        )
        with pytest.raises(AppError) as caught:
            await WorkflowCallbackService(session, _settings()).handle(
                failure_body,
                timestamp=failure_headers["X-DocuFlow-Callback-Timestamp"],
                signature=failure_headers["X-DocuFlow-Callback-Signature"],
            )
    assert caught.value.status_code == 409


@pytest.mark.parametrize(
    "kwargs",
    [
        {"secret": "wrong-secret"},
        {"timestamp": 1},
    ],
)
async def test_invalid_authentication_is_rejected(
    session_factory: async_sessionmaker[AsyncSession],
    kwargs: dict[str, object],
) -> None:
    ids = await _seed(session_factory)
    body, headers = _callback(ids, **kwargs)  # type: ignore[arg-type]

    async with session_factory() as session:
        with pytest.raises(AppError) as caught:
            await WorkflowCallbackService(session, _settings()).handle(
                body,
                timestamp=headers["X-DocuFlow-Callback-Timestamp"],
                signature=headers["X-DocuFlow-Callback-Signature"],
            )
    assert caught.value.status_code == 401


async def test_callback_route_requires_no_browser_session(
    session_factory: async_sessionmaker[AsyncSession],
    auth_app_factory: object,
) -> None:
    ids = await _seed(session_factory)
    body, headers = _callback(ids)
    app = auth_app_factory(integration_encryption_key=KEY)  # type: ignore[operator]

    async with client_for(app) as client:
        response = await client.post(
            "/api/v1/automation/callbacks/n8n",
            content=body,
            headers=headers,
        )
        invalid_body, invalid_headers = _callback(ids, secret="wrong-secret")
        invalid = await client.post(
            "/api/v1/automation/callbacks/n8n",
            content=invalid_body,
            headers=invalid_headers,
        )

    assert response.status_code == 200
    assert response.json()["status"] == "succeeded"
    assert invalid.status_code == 401

    engine = getattr(app.state, "engine", None)
    if engine is not None:
        await engine.dispose()

    async with session_factory() as session:
        execution = await session.get(WorkflowExecution, ids["execution_id"])
        assert execution is not None
        assert execution.status == "succeeded"
