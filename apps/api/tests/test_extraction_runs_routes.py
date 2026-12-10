"""Extraction history endpoint tests."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org, upload_invoice
from tests.helpers import client_for, execute, register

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


async def _insert_run(
    database_url: str,
    document_id: str,
    *,
    status: str,
    provider: str,
    age_hours: int,
) -> uuid.UUID:
    run_id = uuid.uuid4()
    started_at = datetime.now(UTC) - timedelta(hours=age_hours)
    completed_at = None if status == "running" else started_at
    await execute(
        database_url,
        """
        insert into extraction_runs (
            id, document_id, provider, model, schema_version, status, page_count,
            error_code, started_at, completed_at
        )
        values (
            :id, :document_id, :provider, 'test-model', '1.0', :status, 1,
            :error_code, :started_at, :completed_at
        )
        """,
        id=run_id,
        document_id=uuid.UUID(document_id),
        provider=provider,
        status=status,
        error_code=None if status == "succeeded" else "provider_timeout",
        started_at=started_at,
        completed_at=completed_at,
    )
    return run_id


async def test_lists_runs_newest_first(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    organization_id = await create_org(client)
    uploaded = await upload_invoice(client, organization_id)
    document_id = str(uploaded.json()["id"])
    await _insert_run(
        test_database_url,
        document_id,
        status="failed",
        provider="openai",
        age_hours=2,
    )
    newer = await _insert_run(
        test_database_url,
        document_id,
        status="succeeded",
        provider="openai",
        age_hours=1,
    )

    response = await client.get(f"{BASE}/documents/{document_id}/extractions")

    assert response.status_code == 200
    body = response.json()
    assert len(body["items"]) == 2
    assert body["items"][0]["id"] == str(newer)
    assert body["items"][0]["status"] == "succeeded"
    assert body["items"][1]["status"] == "failed"
    assert "raw_result_reference" not in body["items"][0]
    assert body["items"][0]["model"] == "test-model"


async def test_limit_is_applied(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    organization_id = await create_org(client)
    uploaded = await upload_invoice(client, organization_id)
    document_id = str(uploaded.json()["id"])
    for index in range(3):
        await _insert_run(
            test_database_url,
            document_id,
            status="succeeded",
            provider="openai",
            age_hours=index + 1,
        )

    response = await client.get(
        f"{BASE}/documents/{document_id}/extractions",
        params={"limit": 1},
    )

    assert response.status_code == 200
    assert len(response.json()["items"]) == 1


async def test_cross_organization_history_is_hidden(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, app = storage_client
    organization_id = await create_org(client)
    uploaded = await upload_invoice(client, organization_id)
    document_id = str(uploaded.json()["id"])

    async with client_for(app) as outsider:
        assert (await register(outsider, email="outsider@example.com")).status_code == 201
        response = await outsider.get(f"{BASE}/documents/{document_id}/extractions")

    assert response.status_code == 404


async def test_history_requires_authentication(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    _, app = storage_client
    async with client_for(app) as anonymous:
        response = await anonymous.get(f"{BASE}/documents/{uuid.uuid4()}/extractions")

    assert response.status_code == 401
