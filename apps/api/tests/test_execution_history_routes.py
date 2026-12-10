"""Workflow execution history and retry API tests."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org
from tests.helpers import client_for, execute, post, register

from app.models import (
    AuditLog,
    Document,
    Integration,
    OutboxEvent,
    WorkflowExecution,
)

BASE = "/api/v1"


@pytest.fixture(autouse=True)
async def clean_tables(
    test_database_url: str,
    migrated_database: None,
) -> None:
    yield
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "TRUNCATE TABLE documents, jobs, invitations, organization_members, "
                    "sessions, users, organizations RESTART IDENTITY CASCADE"
                )
            )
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


async def _seed_resources(
    factory: async_sessionmaker[AsyncSession],
    organization_id: str,
    user_id: str,
) -> tuple[uuid.UUID, uuid.UUID]:
    async with factory() as session:
        document = Document(
            organization_id=uuid.UUID(organization_id),
            uploaded_by=uuid.UUID(user_id),
            storage_key=uuid.uuid4().hex,
            filename="invoice.pdf",
            mime_type="application/pdf",
            size_bytes=100,
            checksum="e" * 64,
            page_count=1,
            status="approved",
        )
        integration = Integration(
            organization_id=uuid.UUID(organization_id),
            type="n8n",
            name="Sandbox n8n",
            encrypted_config_reference="unused-in-history-tests",
            status="active",
        )
        session.add_all([document, integration])
        await session.commit()
        return document.id, integration.id


async def _add_execution(
    factory: async_sessionmaker[AsyncSession],
    *,
    organization_id: str,
    document_id: uuid.UUID,
    integration_id: uuid.UUID,
    status: str = "failed",
    event_status: str = "failed",
    attempts: int = 3,
    created_at: datetime | None = None,
) -> tuple[uuid.UUID, uuid.UUID]:
    async with factory() as session:
        event = OutboxEvent(
            organization_id=uuid.UUID(organization_id),
            aggregate_type="document",
            aggregate_id=document_id,
            event_type="document.approved",
            payload_json={"document_id": str(document_id)},
            status=event_status,
            attempts=attempts,
        )
        session.add(event)
        await session.flush()
        execution = WorkflowExecution(
            organization_id=uuid.UUID(organization_id),
            outbox_event_id=event.id,
            integration_id=integration_id,
            status=status,
            attempt=attempts,
            started_at=datetime.now(UTC),
            finished_at=datetime.now(UTC) if status in {"failed", "succeeded"} else None,
            response_summary={"error": "previous failure"} if status == "failed" else None,
        )
        if created_at is not None:
            execution.created_at = created_at
        session.add(execution)
        await session.commit()
        return execution.id, event.id


async def _setup(
    client: AsyncClient,
    factory: async_sessionmaker[AsyncSession],
    *,
    status: str = "failed",
    event_status: str = "failed",
) -> dict[str, uuid.UUID | str]:
    organization_id = await create_org(client)
    me = await client.get(f"{BASE}/users/me")
    user_id = str(me.json()["id"])
    document_id, integration_id = await _seed_resources(
        factory,
        organization_id,
        user_id,
    )
    execution_id, event_id = await _add_execution(
        factory,
        organization_id=organization_id,
        document_id=document_id,
        integration_id=integration_id,
        status=status,
        event_status=event_status,
    )
    return {
        "organization_id": organization_id,
        "user_id": user_id,
        "document_id": document_id,
        "integration_id": integration_id,
        "execution_id": execution_id,
        "event_id": event_id,
    }


async def test_list_and_detail(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = storage_client[0]
    ids = await _setup(client, session_factory)
    now = datetime.now(UTC)
    for index, status in enumerate(("failed", "timed_out")):
        await _add_execution(
            session_factory,
            organization_id=str(ids["organization_id"]),
            document_id=ids["document_id"],  # type: ignore[arg-type]
            integration_id=ids["integration_id"],  # type: ignore[arg-type]
            status=status,
            event_status="dispatched",
            attempts=1,
            created_at=now + timedelta(seconds=index + 1),
        )

    listing = await client.get(
        f"{BASE}/organizations/{ids['organization_id']}/automation/executions",
        params={"limit": 2, "offset": 0},
    )
    filtered = await client.get(
        f"{BASE}/organizations/{ids['organization_id']}/automation/executions",
        params={"status": "timed_out"},
    )
    detail = await client.get(
        f"{BASE}/organizations/{ids['organization_id']}/automation/executions/{ids['execution_id']}"
    )

    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2
    assert body["items"][0]["event_type"] == "document.approved"
    assert body["items"][0]["integration_name"] == "Sandbox n8n"
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["status"] == "timed_out"
    assert detail.status_code == 200
    assert detail.json()["id"] == str(ids["execution_id"])
    assert detail.json()["document_id"] == str(ids["document_id"])


async def test_retry_requeues_event_and_audits(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = storage_client[0]
    ids = await _setup(client, session_factory)

    response = await post(
        client,
        f"{BASE}/organizations/{ids['organization_id']}/automation/executions/"
        f"{ids['execution_id']}/retry",
    )

    assert response.status_code == 202
    assert response.json()["status"] == "retry_scheduled"

    async with session_factory() as session:
        execution = await session.get(WorkflowExecution, ids["execution_id"])
        event = await session.get(OutboxEvent, ids["event_id"])
        document = await session.get(Document, ids["document_id"])
        audit = await session.scalar(
            select(AuditLog).where(
                AuditLog.action == "workflow.retry_requested",
                AuditLog.resource_id == ids["execution_id"],
            )
        )
        assert execution is not None
        assert execution.status == "retry_scheduled"
        assert execution.finished_at is None
        assert event is not None
        assert event.status == "pending"
        assert event.attempts == 0
        assert event.locked_at is None
        assert document is not None
        assert document.status == "approved"
        assert audit is not None
        assert audit.actor_id == uuid.UUID(str(ids["user_id"]))
        assert audit.metadata_json["previous_status"] == "failed"

    second = await post(
        client,
        f"{BASE}/organizations/{ids['organization_id']}/automation/executions/"
        f"{ids['execution_id']}/retry",
    )
    assert second.status_code == 409


async def test_succeeded_execution_cannot_retry(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client = storage_client[0]
    ids = await _setup(
        client,
        session_factory,
        status="succeeded",
        event_status="dispatched",
    )

    response = await post(
        client,
        f"{BASE}/organizations/{ids['organization_id']}/automation/executions/"
        f"{ids['execution_id']}/retry",
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"


@pytest.mark.parametrize("role", ["reviewer", "viewer"])
async def test_roles_cannot_read_or_retry(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
    test_database_url: str,
    role: str,
) -> None:
    client, app = storage_client
    ids = await _setup(client, session_factory)

    async with client_for(app) as member:
        assert (await register(member, email=f"{role}-execution@example.com")).status_code == 201
        me = await member.get(f"{BASE}/users/me")
        await execute(
            test_database_url,
            """
            insert into organization_members (id, organization_id, user_id, role, status)
            values (:id, :organization_id, :user_id, :role, 'active')
            """,
            id=uuid.uuid4(),
            organization_id=uuid.UUID(str(ids["organization_id"])),
            user_id=uuid.UUID(me.json()["id"]),
            role=role,
        )
        listing = await member.get(
            f"{BASE}/organizations/{ids['organization_id']}/automation/executions"
        )
        retried = await post(
            member,
            f"{BASE}/organizations/{ids['organization_id']}/automation/executions/"
            f"{ids['execution_id']}/retry",
        )

    assert listing.status_code == 403
    assert retried.status_code == 403


async def test_cross_organization_execution_is_hidden(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client, app = storage_client
    ids = await _setup(client, session_factory)

    async with client_for(app) as outsider:
        assert (await register(outsider, email="outsider@example.com")).status_code == 201
        response = await outsider.get(
            f"{BASE}/organizations/{ids['organization_id']}/automation/executions/"
            f"{ids['execution_id']}"
        )

    assert response.status_code == 404
