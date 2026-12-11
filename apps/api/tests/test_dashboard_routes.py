"""Dashboard summary API tests."""

import uuid

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org
from tests.helpers import execute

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
                    "TRUNCATE TABLE audit_logs, documents, jobs, invitations, "
                    "organization_members, sessions, users, organizations "
                    "RESTART IDENTITY CASCADE"
                )
            )
    finally:
        await engine.dispose()


async def _seed_document(
    database_url: str,
    *,
    organization_id: str,
    status: str,
    suffix: str,
) -> uuid.UUID:
    document_id = uuid.uuid4()
    await execute(
        database_url,
        """
        insert into documents (
            id, organization_id, storage_key, filename, mime_type, size_bytes,
            checksum, page_count, status, version
        )
        values (
            :id, :organization_id, :storage_key, :filename, 'application/pdf',
            1024, :checksum, 1, :status, 1
        )
        """,
        id=document_id,
        organization_id=uuid.UUID(organization_id),
        storage_key=f"org/{organization_id}/{suffix}.pdf",
        filename=f"{suffix}.pdf",
        checksum=(suffix * 64)[:64],
        status=status,
    )
    return document_id


async def test_dashboard_counts_by_status_and_recent_activity(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    organization_id = await create_org(client)
    me = await client.get(f"{BASE}/users/me")
    actor_id = me.json()["id"]

    first = await _seed_document(
        test_database_url,
        organization_id=organization_id,
        status="review_required",
        suffix="a",
    )
    await _seed_document(
        test_database_url,
        organization_id=organization_id,
        status="review_required",
        suffix="b",
    )
    await _seed_document(
        test_database_url,
        organization_id=organization_id,
        status="approved",
        suffix="c",
    )
    await _seed_document(
        test_database_url,
        organization_id=organization_id,
        status="failed",
        suffix="d",
    )
    await execute(
        test_database_url,
        """
        insert into audit_logs (
            id, organization_id, actor_type, actor_id, action, resource_type,
            resource_id, metadata_json, request_id
        )
        values (
            :id, :organization_id, 'user', :actor_id, 'document.approved',
            'document', :resource_id, '{}'::jsonb, 'req-dashboard'
        )
        """,
        id=uuid.uuid4(),
        organization_id=uuid.UUID(organization_id),
        actor_id=uuid.UUID(actor_id),
        resource_id=first,
    )

    response = await client.get(f"{BASE}/organizations/{organization_id}/dashboard")

    assert response.status_code == 200
    body = response.json()
    assert body["window_days"] == 30
    assert body["counts"]["total_documents"] == 4
    assert body["counts"]["review_required"] == 2
    assert body["counts"]["approved"] == 1
    assert body["counts"]["failed"] == 1
    assert len(body["recent_activity"]) == 1
    assert body["recent_activity"][0]["action"] == "document.approved"


async def test_dashboard_is_tenant_scoped(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    own_org = await create_org(client, name="Own Org")
    foreign_org = str(uuid.uuid4())
    await execute(
        test_database_url,
        """
        insert into organizations (id, name, slug, default_currency)
        values (:id, 'Foreign Org', :slug, 'USD')
        """,
        id=uuid.UUID(foreign_org),
        slug=f"foreign-{foreign_org[:8]}",
    )

    await _seed_document(
        test_database_url,
        organization_id=own_org,
        status="approved",
        suffix="e",
    )
    await _seed_document(
        test_database_url,
        organization_id=foreign_org,
        status="review_required",
        suffix="f",
    )

    response = await client.get(f"{BASE}/organizations/{own_org}/dashboard")

    assert response.status_code == 200
    body = response.json()
    assert body["counts"]["total_documents"] == 1
    assert body["counts"]["approved"] == 1
    assert body["counts"]["review_required"] == 0
