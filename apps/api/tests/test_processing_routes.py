"""Document processing endpoint tests."""

import uuid

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org, upload_invoice
from tests.helpers import client_for, execute, post, register, scalar

from app.domain.jobs import EXTRACT_INVOICE_JOB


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


async def _upload(client: AsyncClient) -> tuple[str, str]:
    organization_id = await create_org(client)
    response = await upload_invoice(client, organization_id)
    assert response.status_code == 201
    return organization_id, str(response.json()["id"])


async def _set_status(
    database_url: str,
    document_id: str,
    status: str,
    *,
    clear_jobs: bool = True,
) -> None:
    if clear_jobs:
        await execute(database_url, "delete from jobs")
    await execute(
        database_url,
        "update documents set status = :status where id = :id",
        status=status,
        id=uuid.UUID(document_id),
    )


async def test_upload_enqueues_extraction_job(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    organization_id, document_id = await _upload(client)

    job_type = await scalar(
        test_database_url,
        "select type from jobs where payload_json->>'document_id' = :document_id",
        document_id=document_id,
    )
    job_status = await scalar(test_database_url, "select status from jobs")

    assert job_type == EXTRACT_INVOICE_JOB
    assert job_status == "pending"
    detail = await client.get(f"/api/v1/documents/{document_id}")
    assert detail.json()["status"] == "queued"
    assert detail.json()["organization_id"] == organization_id


async def test_process_endpoint_queues_uploaded_document(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "uploaded")

    response = await post(client, f"/api/v1/documents/{document_id}/process")

    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert response.json()["version"] == 2
    assert await scalar(test_database_url, "select count(*) from jobs") == 1


async def test_process_endpoint_rejects_wrong_state(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)

    response = await post(client, f"/api/v1/documents/{document_id}/process")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_transition"


async def test_retry_endpoint_queues_failed_document(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "failed")

    response = await post(client, f"/api/v1/documents/{document_id}/retry")

    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert await scalar(test_database_url, "select count(*) from jobs") == 1


async def test_retry_endpoint_reuses_active_extraction_job(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "failed", clear_jobs=False)

    response = await post(client, f"/api/v1/documents/{document_id}/retry")

    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert await scalar(test_database_url, "select count(*) from jobs") == 1


async def test_retry_endpoint_rejects_non_failed_document(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)

    response = await post(client, f"/api/v1/documents/{document_id}/retry")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_transition"


async def test_viewer_cannot_process(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "uploaded")

    async with client_for(app) as viewer:
        assert (await register(viewer, email="viewer@example.com")).status_code == 201
        me = await viewer.get("/api/v1/users/me")
        await execute(
            test_database_url,
            """
            insert into organization_members (id, organization_id, user_id, role, status)
            values (:id, :organization_id, :user_id, 'viewer', 'active')
            """,
            id=uuid.uuid4(),
            organization_id=uuid.UUID(organization_id),
            user_id=uuid.UUID(me.json()["id"]),
        )
        response = await post(viewer, f"/api/v1/documents/{document_id}/process")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


async def test_cross_organization_process_is_hidden(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    _, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "uploaded")

    async with client_for(app) as outsider:
        assert (await register(outsider, email="outsider@example.com")).status_code == 201
        response = await post(outsider, f"/api/v1/documents/{document_id}/process")

    assert response.status_code == 404
