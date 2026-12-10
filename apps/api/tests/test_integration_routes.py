"""Integration configuration endpoint tests."""

import base64
import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org
from tests.helpers import client_for, execute, post, register, request_with_csrf

from app.services.integrations import IntegrationService

BASE = "/api/v1"
KEY = base64.urlsafe_b64encode(b"r" * 32).decode("ascii")
PAYLOAD = {
    "type": "n8n",
    "name": "Sandbox n8n",
    "webhook_url": "https://n8n.example.com/webhook/secret-token",
    "signing_secret": "super-secret-signing-key",
}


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
async def integration_client(
    auth_app_factory: object,
) -> AsyncClient:
    app = auth_app_factory(integration_encryption_key=KEY)  # type: ignore[operator]
    async with client_for(app) as client:
        yield client
    engine = getattr(app.state, "engine", None)
    if engine is not None:
        await engine.dispose()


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


async def test_create_and_list_masks_secrets(integration_client: AsyncClient) -> None:
    client = integration_client
    organization_id = await create_org(client)

    created = await post(
        client,
        f"{BASE}/organizations/{organization_id}/integrations",
        json=PAYLOAD,
    )

    assert created.status_code == 201
    body = created.json()
    assert body["status"] == "unverified"
    assert body["webhook_url_masked"] == "https://n8n.example.com/webhook/****"
    assert body["signing_secret_masked"] == "••••••••"
    assert body["signing_secret_set"] is True
    assert "super-secret-signing-key" not in created.text
    assert "secret-token" not in created.text

    listing = await client.get(f"{BASE}/organizations/{organization_id}/integrations")

    assert listing.status_code == 200
    assert len(listing.json()["items"]) == 1
    assert "super-secret-signing-key" not in listing.text
    assert "secret-token" not in listing.text


async def test_update_integration(integration_client: AsyncClient) -> None:
    client = integration_client
    organization_id = await create_org(client)
    created = await post(
        client,
        f"{BASE}/organizations/{organization_id}/integrations",
        json=PAYLOAD,
    )
    integration_id = created.json()["id"]

    response = await request_with_csrf(
        client,
        "PATCH",
        f"{BASE}/organizations/{organization_id}/integrations/{integration_id}",
        json={
            "name": "Renamed",
            "webhook_url": "https://hooks.example.com/n8n/new-token",
        },
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Renamed"
    assert response.json()["webhook_url_masked"] == "https://hooks.example.com/n8n/****"
    assert response.json()["status"] == "unverified"


async def test_test_connection_route(
    integration_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = integration_client
    organization_id = await create_org(client)
    created = await post(
        client,
        f"{BASE}/organizations/{organization_id}/integrations",
        json=PAYLOAD,
    )

    async def fake_test(
        self: IntegrationService,
        org_id: uuid.UUID,
        integration_id: uuid.UUID,
    ):
        integration = await self._get(org_id, integration_id)
        integration.status = "active"
        integration.last_tested_at = datetime.now(UTC)
        await self._db.commit()
        await self._db.refresh(integration)
        return self._response(integration)

    monkeypatch.setattr(IntegrationService, "test_connection", fake_test)

    response = await post(
        client,
        f"{BASE}/organizations/{organization_id}/integrations/{created.json()['id']}/test",
    )

    assert response.status_code == 200
    assert response.json()["status"] == "active"


async def test_reviewer_and_viewer_cannot_manage(
    integration_client: AsyncClient,
    auth_app_factory: object,
    test_database_url: str,
) -> None:
    client = integration_client
    organization_id = await create_org(client)
    app = auth_app_factory(integration_encryption_key=KEY)  # type: ignore[operator]

    for role in ("reviewer", "viewer"):
        async with client_for(app) as member:
            await _add_member(
                test_database_url,
                organization_id,
                member,
                role=role,
                email=f"{role}-integration@example.com",
            )
            listing = await member.get(f"{BASE}/organizations/{organization_id}/integrations")
            created = await post(
                member,
                f"{BASE}/organizations/{organization_id}/integrations",
                json=PAYLOAD,
            )

        assert listing.status_code == 403
        assert created.status_code == 403


async def test_admin_can_manage(
    integration_client: AsyncClient,
    auth_app_factory: object,
    test_database_url: str,
) -> None:
    client = integration_client
    organization_id = await create_org(client)
    app = auth_app_factory(integration_encryption_key=KEY)  # type: ignore[operator]

    async with client_for(app) as admin:
        await _add_member(
            test_database_url,
            organization_id,
            admin,
            role="admin",
            email="admin-integration@example.com",
        )
        created = await post(
            admin,
            f"{BASE}/organizations/{organization_id}/integrations",
            json=PAYLOAD,
        )
        listing = await admin.get(f"{BASE}/organizations/{organization_id}/integrations")

    assert created.status_code == 201
    assert listing.status_code == 200


async def test_duplicate_name_conflicts(integration_client: AsyncClient) -> None:
    client = integration_client
    organization_id = await create_org(client)
    first = await post(
        client,
        f"{BASE}/organizations/{organization_id}/integrations",
        json=PAYLOAD,
    )
    second = await post(
        client,
        f"{BASE}/organizations/{organization_id}/integrations",
        json=PAYLOAD,
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "integration_name_conflict"


async def test_invalid_payloads(integration_client: AsyncClient) -> None:
    client = integration_client
    organization_id = await create_org(client)

    short_secret = await post(
        client,
        f"{BASE}/organizations/{organization_id}/integrations",
        json={**PAYLOAD, "signing_secret": "short"},
    )
    bad_url = await post(
        client,
        f"{BASE}/organizations/{organization_id}/integrations",
        json={**PAYLOAD, "webhook_url": "not-a-url"},
    )

    assert short_secret.status_code == 422
    assert bad_url.status_code == 422


async def test_cross_organization_integration_is_hidden(
    integration_client: AsyncClient,
    auth_app_factory: object,
) -> None:
    client = integration_client
    organization_id = await create_org(client)
    created = await post(
        client,
        f"{BASE}/organizations/{organization_id}/integrations",
        json=PAYLOAD,
    )
    app = auth_app_factory(integration_encryption_key=KEY)  # type: ignore[operator]

    async with client_for(app) as outsider:
        assert (await register(outsider, email="outsider@example.com")).status_code == 201
        response = await outsider.get(
            f"{BASE}/organizations/{organization_id}/integrations/{created.json()['id']}"
        )

    assert response.status_code == 404
