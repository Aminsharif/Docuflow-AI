"""Authorized document deletion and retention cleanup tests."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org, upload_invoice
from tests.helpers import client_for, execute, register, request_with_csrf, scalar

from app.domain.jobs import DELETE_DOCUMENT_JOB, JobStatus
from app.jobs.queue import JobQueue
from app.jobs.registry import JobRegistry
from app.services.retention import (
    RetentionCleanup,
    build_delete_document_handler,
)
from app.storage.base import StorageError

BASE = "/api/v1"

_TRUNCATE = (
    "TRUNCATE TABLE demo_sessions, rate_limit_counters, workflow_executions, "
    "outbox_events, audit_logs, validation_results, invoice_items, invoices, "
    "extraction_runs, field_changes, approvals, idempotency_keys, integrations, "
    "documents, jobs, invitations, organization_members, sessions, users, "
    "organizations RESTART IDENTITY CASCADE"
)


@pytest.fixture(autouse=True)
async def clean_tables(
    test_database_url: str,
    migrated_database: None,
) -> None:
    await _reset(test_database_url)
    yield
    await _reset(test_database_url)


async def _reset(database_url: str) -> None:
    engine = create_async_engine(database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(text(_TRUNCATE))
    finally:
        await engine.dispose()


async def _upload(
    client: Any,
    *,
    filename: str = "delete-me.pdf",
) -> tuple[str, str]:
    organization_id = await create_org(client)
    uploaded = await upload_invoice(client, organization_id, filename=filename)
    assert uploaded.status_code == 201
    return organization_id, str(uploaded.json()["id"])


def _deletion_queue(app: Any, storage: Any = None) -> JobQueue:
    resolved_storage = storage if storage is not None else app.state.storage
    registry = JobRegistry({DELETE_DOCUMENT_JOB: build_delete_document_handler(resolved_storage)})
    return JobQueue(
        app.state.session_factory,
        app.state.settings,
        registry,
        worker_id="deletion-test",
    )


async def _insert_dependent_rows(
    database_url: str,
    *,
    organization_id: str,
    document_id: str,
) -> None:
    invoice_id = uuid.uuid4()
    await execute(
        database_url,
        """
        insert into invoices (
            id, organization_id, document_id, document_type, vendor_name,
            invoice_number, currency, subtotal, tax_total, total, version
        )
        values (
            :invoice_id, :organization_id, :document_id, 'invoice', 'Delete Demo',
            'DEL-1', 'USD', 10, 1, 11, 1
        )
        """,
        invoice_id=invoice_id,
        organization_id=uuid.UUID(organization_id),
        document_id=uuid.UUID(document_id),
    )
    await execute(
        database_url,
        """
        insert into validation_results (
            id, document_id, invoice_id, rule_code, severity, message,
            field_path, rule_version
        )
        values (
            :id, :document_id, :invoice_id, 'required.vendor_name', 'error',
            'Vendor is required.', 'vendor_name', '1.0'
        )
        """,
        id=uuid.uuid4(),
        document_id=uuid.UUID(document_id),
        invoice_id=invoice_id,
    )
    event_id = uuid.uuid4()
    await execute(
        database_url,
        """
        insert into outbox_events (
            id, organization_id, aggregate_type, aggregate_id, event_type,
            payload_json, status, attempts
        )
        values (
            :id, :organization_id, 'document', :document_id,
            'document.approved', '{}'::jsonb, 'failed', 1
        )
        """,
        id=event_id,
        organization_id=uuid.UUID(organization_id),
        document_id=uuid.UUID(document_id),
    )
    await execute(
        database_url,
        """
        insert into workflow_executions (
            id, organization_id, outbox_event_id, status, attempt
        )
        values (:id, :organization_id, :event_id, 'failed', 1)
        """,
        id=uuid.uuid4(),
        organization_id=uuid.UUID(organization_id),
        event_id=event_id,
    )


async def _insert_active_automation(
    database_url: str,
    *,
    organization_id: str,
    document_id: str,
    event_status: str,
    execution_status: str,
) -> None:
    event_id = uuid.uuid4()
    await execute(
        database_url,
        """
        insert into outbox_events (
            id, organization_id, aggregate_type, aggregate_id, event_type,
            payload_json, status, attempts
        )
        values (
            :id, :organization_id, 'document', :document_id,
            'document.approved', '{}'::jsonb, :status, 1
        )
        """,
        id=event_id,
        organization_id=uuid.UUID(organization_id),
        document_id=uuid.UUID(document_id),
        status=event_status,
    )
    await execute(
        database_url,
        """
        insert into workflow_executions (
            id, organization_id, outbox_event_id, status, attempt
        )
        values (:id, :organization_id, :event_id, :status, 1)
        """,
        id=uuid.uuid4(),
        organization_id=uuid.UUID(organization_id),
        event_id=event_id,
        status=execution_status,
    )


async def test_owner_deletes_document_rows_and_stored_object(
    storage_app_factory: Any,
    test_database_url: str,
) -> None:
    app = storage_app_factory()
    try:
        async with client_for(app) as client:
            organization_id, document_id = await _upload(client)
            storage_key = await scalar(
                test_database_url,
                "select storage_key from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            await _insert_dependent_rows(
                test_database_url,
                organization_id=organization_id,
                document_id=document_id,
            )

            response = await request_with_csrf(
                client,
                "DELETE",
                f"{BASE}/documents/{document_id}",
            )
            detail = await client.get(f"{BASE}/documents/{document_id}")
            listing = await client.get(f"{BASE}/organizations/{organization_id}/documents")

        assert response.status_code == 202
        assert detail.status_code == 404
        assert listing.status_code == 200
        assert listing.json()["total"] == 0
        assert (
            await scalar(
                test_database_url,
                "select status from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            == "deleting"
        )
        assert await app.state.storage.exists(storage_key) is True

        queue = _deletion_queue(app)
        assert await queue.run_once() is True

        assert (
            await scalar(
                test_database_url,
                "select count(*) from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            == 0
        )
        assert (
            await scalar(
                test_database_url,
                "select count(*) from invoices where organization_id = :id",
                id=uuid.UUID(organization_id),
            )
            == 0
        )
        assert (
            await scalar(
                test_database_url,
                "select count(*) from validation_results where document_id = :id",
                id=uuid.UUID(document_id),
            )
            == 0
        )
        assert (
            await scalar(
                test_database_url,
                "select count(*) from outbox_events where organization_id = :id",
                id=uuid.UUID(organization_id),
            )
            == 0
        )
        assert (
            await scalar(
                test_database_url,
                "select count(*) from workflow_executions where organization_id = :id",
                id=uuid.UUID(organization_id),
            )
            == 0
        )
        assert (
            await scalar(
                test_database_url,
                "select count(*) from jobs where payload_json->>'document_id' = :id "
                "and type = 'extract_invoice'",
                id=document_id,
            )
            == 0
        )
        assert (
            await scalar(
                test_database_url,
                "select count(*) from jobs where payload_json->>'document_id' = :id "
                "and type = 'delete_document'",
                id=document_id,
            )
            == 1
        )
        assert (
            await scalar(
                test_database_url,
                "select count(*) from audit_logs where action = 'document.deleted' "
                "and resource_id = :id",
                id=uuid.UUID(document_id),
            )
            == 1
        )
        assert await app.state.storage.exists(storage_key) is False
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_viewer_cannot_delete_and_cross_tenant_is_hidden(
    storage_app_factory: Any,
    test_database_url: str,
) -> None:
    app = storage_app_factory()
    try:
        async with client_for(app) as owner:
            _, document_id = await _upload(owner)

        async with client_for(app) as viewer:
            assert (await register(viewer, email="viewer-delete@example.com")).status_code == 201
            me = await viewer.get(f"{BASE}/users/me")
            await execute(
                test_database_url,
                """
                insert into organization_members (
                    id, organization_id, user_id, role, status
                )
                select :id, organization_id, :user_id, 'viewer', 'active'
                from documents where id = :document_id
                """,
                id=uuid.uuid4(),
                user_id=uuid.UUID(me.json()["id"]),
                document_id=uuid.UUID(document_id),
            )
            viewer_response = await request_with_csrf(
                viewer,
                "DELETE",
                f"{BASE}/documents/{document_id}",
            )

        async with client_for(app) as outsider:
            assert (
                await register(outsider, email="outsider-delete@example.com")
            ).status_code == 201
            outsider_response = await request_with_csrf(
                outsider,
                "DELETE",
                f"{BASE}/documents/{document_id}",
            )

        assert viewer_response.status_code == 403
        assert outsider_response.status_code == 404
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_deletion_is_blocked_while_extraction_is_running(
    storage_app_factory: Any,
    test_database_url: str,
) -> None:
    app = storage_app_factory()
    try:
        async with client_for(app) as client:
            _, document_id = await _upload(client)
            await execute(
                test_database_url,
                """
                update jobs
                set status = 'running', locked_at = now(), locked_by = 'delete-test'
                where type = 'extract_invoice'
                  and payload_json->>'document_id' = :document_id
                """,
                document_id=document_id,
            )
            response = await request_with_csrf(
                client,
                "DELETE",
                f"{BASE}/documents/{document_id}",
            )

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "document_busy"
        assert (
            await scalar(
                test_database_url,
                "select status from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            == "queued"
        )
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_deletion_cancels_queued_automation(
    storage_app_factory: Any,
    test_database_url: str,
) -> None:
    app = storage_app_factory()
    try:
        async with client_for(app) as client:
            organization_id, document_id = await _upload(client)
            await _insert_active_automation(
                test_database_url,
                organization_id=organization_id,
                document_id=document_id,
                event_status="pending",
                execution_status="pending",
            )
            response = await request_with_csrf(
                client,
                "DELETE",
                f"{BASE}/documents/{document_id}",
            )

        assert response.status_code == 202
        assert (
            await scalar(
                test_database_url,
                "select status from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            == "deleting"
        )
        assert (
            await scalar(
                test_database_url,
                "select status from outbox_events where organization_id = :id",
                id=uuid.UUID(organization_id),
            )
            == "failed"
        )
        assert (
            await scalar(
                test_database_url,
                "select status from workflow_executions where organization_id = :id",
                id=uuid.UUID(organization_id),
            )
            == "failed"
        )
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_deletion_is_blocked_by_running_execution(
    storage_app_factory: Any,
    test_database_url: str,
) -> None:
    app = storage_app_factory()
    try:
        async with client_for(app) as client:
            organization_id, document_id = await _upload(client)
            await _insert_active_automation(
                test_database_url,
                organization_id=organization_id,
                document_id=document_id,
                event_status="dispatched",
                execution_status="running",
            )
            response = await request_with_csrf(
                client,
                "DELETE",
                f"{BASE}/documents/{document_id}",
            )

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "document_busy"
        assert (
            await scalar(
                test_database_url,
                "select status from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            == "queued"
        )
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_deletion_is_blocked_by_in_flight_delivery(
    storage_app_factory: Any,
    test_database_url: str,
) -> None:
    app = storage_app_factory()
    try:
        async with client_for(app) as client:
            organization_id, document_id = await _upload(client)
            await _insert_active_automation(
                test_database_url,
                organization_id=organization_id,
                document_id=document_id,
                event_status="dispatching",
                execution_status="pending",
            )
            response = await request_with_csrf(
                client,
                "DELETE",
                f"{BASE}/documents/{document_id}",
            )

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "document_busy"
        assert (
            await scalar(
                test_database_url,
                "select status from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            == "queued"
        )
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_storage_failure_keeps_the_document(
    storage_app_factory: Any,
    test_database_url: str,
) -> None:
    app = storage_app_factory()
    try:
        async with client_for(app) as client:
            _, document_id = await _upload(client)
            storage_key = await scalar(
                test_database_url,
                "select storage_key from documents where id = :id",
                id=uuid.UUID(document_id),
            )

            class FailingStorage:
                async def delete(self, key: str) -> None:
                    raise StorageError("simulated storage failure")

            response = await request_with_csrf(
                client,
                "DELETE",
                f"{BASE}/documents/{document_id}",
            )

        assert response.status_code == 202
        assert (
            await scalar(
                test_database_url,
                "select count(*) from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            == 1
        )
        assert (
            await scalar(
                test_database_url,
                "select status from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            == "deleting"
        )
        assert await app.state.storage.exists(storage_key) is True

        failing_queue = _deletion_queue(app, FailingStorage())
        assert await failing_queue.run_once() is True
        assert (
            await scalar(
                test_database_url,
                "select count(*) from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            == 1
        )
        assert await app.state.storage.exists(storage_key) is True
        assert (
            await scalar(
                test_database_url,
                "select status from jobs where payload_json->>'document_id' = :id "
                "and type = 'delete_document'",
                id=document_id,
            )
            == JobStatus.PENDING.value
        )

        retry_queue = _deletion_queue(app)
        assert await retry_queue.run_once(datetime.now(UTC) + timedelta(hours=1)) is True
        assert (
            await scalar(
                test_database_url,
                "select count(*) from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            == 0
        )
        assert await app.state.storage.exists(storage_key) is False
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_retention_cleanup_deletes_old_documents(
    storage_app_factory: Any,
    test_database_url: str,
) -> None:
    app = storage_app_factory(
        document_retention_days=1,
        retention_cleanup_interval_seconds=3600,
    )
    try:
        async with client_for(app) as client:
            _, document_id = await _upload(client, filename="old.pdf")
        storage_key = await scalar(
            test_database_url,
            "select storage_key from documents where id = :id",
            id=uuid.UUID(document_id),
        )
        await execute(
            test_database_url,
            "update documents set created_at = :created_at where id = :id",
            created_at=datetime.now(UTC) - timedelta(days=2),
            id=uuid.UUID(document_id),
        )

        cleanup = RetentionCleanup(
            app.state.session_factory,
            app.state.settings,
            app.state.storage,
            interval_seconds=0,
        )
        assert await cleanup.run_once() is True
        assert (
            await scalar(
                test_database_url,
                "select status from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            == "deleting"
        )
        assert await app.state.storage.exists(storage_key) is True

        queue = _deletion_queue(app)
        assert await queue.run_once() is True

        assert (
            await scalar(
                test_database_url,
                "select count(*) from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            == 0
        )
        assert await app.state.storage.exists(storage_key) is False
        assert (
            await scalar(
                test_database_url,
                "select count(*) from audit_logs where action = 'document.deleted' "
                "and resource_id = :id and metadata_json->>'reason' = 'retention'",
                id=uuid.UUID(document_id),
            )
            == 1
        )
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_retention_is_disabled_when_days_is_zero(
    storage_app_factory: Any,
    test_database_url: str,
) -> None:
    app = storage_app_factory(document_retention_days=0)
    try:
        async with client_for(app) as client:
            _, document_id = await _upload(client)

        cleanup = RetentionCleanup(
            app.state.session_factory,
            app.state.settings,
            app.state.storage,
            interval_seconds=0,
        )
        assert await cleanup.run_once() is False
        assert (
            await scalar(
                test_database_url,
                "select count(*) from documents where id = :id",
                id=uuid.UUID(document_id),
            )
            == 1
        )
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()
