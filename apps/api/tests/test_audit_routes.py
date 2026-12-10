"""Audit timeline API tests."""

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org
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


async def _seed_audit(
    database_url: str,
    *,
    organization_id: str,
    actor_id: str,
    resource_id: uuid.UUID,
    ages_minutes: tuple[int, ...] = (0, 5, 10),
) -> None:
    actions = ["document.rejected", "document.approved", "document.submitted_for_approval"]
    for action, age in zip(actions, ages_minutes, strict=True):
        await execute(
            database_url,
            """
            insert into audit_logs (
                id, organization_id, actor_type, actor_id, action, resource_type,
                resource_id, metadata_json, request_id, created_at
            )
            values (
                :id, :organization_id, 'user', :actor_id, :action, 'document',
                :resource_id, CAST(:metadata AS jsonb), :request_id, :created_at
            )
            """,
            id=uuid.uuid4(),
            organization_id=uuid.UUID(organization_id),
            actor_id=uuid.UUID(actor_id),
            action=action,
            resource_id=resource_id,
            metadata=json.dumps({"decision": action.split(".")[-1]}),
            request_id=f"req-{action}",
            created_at=datetime.now(UTC) - timedelta(minutes=age),
        )


async def _add_member(
    database_url: str,
    organization_id: str,
    client: AsyncClient,
    *,
    role: str,
    email: str,
) -> None:
    assert (await register(client, email=email)).status_code == 201
    me = await client.get("/api/v1/users/me")
    await execute(
        database_url,
        """
        insert into organization_members (id, organization_id, user_id, role, status)
        values (:id, :organization_id, :user_id, :role, 'active')
        """,
        id=uuid.uuid4(),
        organization_id=uuid.UUID(organization_id),
        user_id=uuid.UUID(me.json()["id"]),
        role=role,
    )


async def _setup(
    client: AsyncClient,
    database_url: str,
) -> tuple[str, uuid.UUID]:
    organization_id = await create_org(client)
    me = await client.get("/api/v1/users/me")
    resource_id = uuid.uuid4()
    await _seed_audit(
        database_url,
        organization_id=organization_id,
        actor_id=me.json()["id"],
        resource_id=resource_id,
    )
    return organization_id, resource_id


async def test_timeline_is_newest_first_with_actor(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    organization_id, _ = await _setup(client, test_database_url)

    response = await client.get(f"{BASE}/organizations/{organization_id}/audit-logs")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert body["items"][0]["action"] == "document.rejected"
    assert body["items"][0]["actor_name"] == "Test User"
    assert body["items"][0]["actor_email"] == "owner@example.com"
    assert body["items"][0]["resource_type"] == "document"
    assert body["items"][0]["metadata"]["decision"] == "rejected"
    assert body["items"][2]["action"] == "document.submitted_for_approval"


async def test_action_and_resource_filters(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    organization_id, resource_id = await _setup(client, test_database_url)

    by_action = await client.get(
        f"{BASE}/organizations/{organization_id}/audit-logs",
        params={"action": "document.approved"},
    )
    by_resource = await client.get(
        f"{BASE}/organizations/{organization_id}/audit-logs",
        params={"resource_id": str(resource_id)},
    )
    missing = await client.get(
        f"{BASE}/organizations/{organization_id}/audit-logs",
        params={"action": "document.completed"},
    )

    assert by_action.status_code == 200
    assert by_action.json()["total"] == 1
    assert by_resource.json()["total"] == 3
    assert missing.json()["total"] == 0


async def test_pagination(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    organization_id, _ = await _setup(client, test_database_url)

    response = await client.get(
        f"{BASE}/organizations/{organization_id}/audit-logs",
        params={"limit": 2, "offset": 2},
    )

    assert response.status_code == 200
    assert response.json()["total"] == 3
    assert len(response.json()["items"]) == 1


@pytest.mark.parametrize("role", ["reviewer", "approver"])
async def test_audit_roles_can_read(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
    role: str,
) -> None:
    client, app = storage_client
    organization_id, _ = await _setup(client, test_database_url)

    async with client_for(app) as member:
        await _add_member(
            test_database_url,
            organization_id,
            member,
            role=role,
            email=f"{role}@example.com",
        )
        response = await member.get(f"{BASE}/organizations/{organization_id}/audit-logs")

    assert response.status_code == 200
    assert response.json()["total"] == 3


async def test_viewer_cannot_read_audit(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, _ = await _setup(client, test_database_url)

    async with client_for(app) as viewer:
        await _add_member(
            test_database_url,
            organization_id,
            viewer,
            role="viewer",
            email="viewer@example.com",
        )
        response = await viewer.get(f"{BASE}/organizations/{organization_id}/audit-logs")

    assert response.status_code == 403


async def test_cross_organization_audit_is_hidden(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, app = storage_client
    organization_id = await create_org(client)

    async with client_for(app) as outsider:
        assert (await register(outsider, email="outsider@example.com")).status_code == 201
        response = await outsider.get(f"{BASE}/organizations/{organization_id}/audit-logs")

    assert response.status_code == 404
