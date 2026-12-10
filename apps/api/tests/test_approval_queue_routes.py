"""Approvals queue API tests."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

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


async def _create_document(
    client: AsyncClient,
    organization_id: str,
    database_url: str,
    *,
    filename: str = "invoice.pdf",
    status: str = "pending_approval",
    vendor: str = "Demo Supplies Ltd",
    number: str = "DEMO-2026-001",
    total: str = "105.00",
    age_minutes: int = 0,
) -> str:
    uploaded = await upload_invoice(
        client,
        organization_id,
        filename=filename,
    )
    document_id = uuid.UUID(uploaded.json()["id"])
    updated_at = datetime.now(UTC) - timedelta(minutes=age_minutes)
    await execute(
        database_url,
        "update documents set status = :status, version = 2, updated_at = :updated_at "
        "where id = :id",
        status=status,
        updated_at=updated_at,
        id=document_id,
    )
    await execute(
        database_url,
        """
        insert into invoices (
            id, organization_id, document_id, document_type, vendor_name,
            invoice_number, currency, subtotal, tax_total, total, version
        )
        values (
            :id, :organization_id, :document_id, 'invoice', :vendor,
            :number, 'USD', :total, 0, :total, 1
        )
        """,
        id=uuid.uuid4(),
        organization_id=uuid.UUID(organization_id),
        document_id=document_id,
        vendor=vendor,
        number=number,
        total=Decimal(total),
    )
    return str(document_id)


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


async def test_default_queue_lists_pending_oldest_first(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    organization_id = await create_org(client)
    older = await _create_document(
        client,
        organization_id,
        test_database_url,
        number="OLD-1",
        age_minutes=30,
    )
    newer = await _create_document(
        client,
        organization_id,
        test_database_url,
        number="NEW-1",
        age_minutes=5,
    )
    await _create_document(
        client,
        organization_id,
        test_database_url,
        number="DONE-1",
        status="approved",
    )

    response = await client.get(f"{BASE}/organizations/{organization_id}/approvals")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert [item["document_id"] for item in body["items"]] == [older, newer]
    assert body["items"][0]["vendor_name"] == "Demo Supplies Ltd"
    assert body["items"][0]["total"] == "105.00"
    assert body["items"][0]["status"] == "pending_approval"
    assert body["items"][0]["document_version"] == 2


async def test_search_filter(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    organization_id = await create_org(client)
    await _create_document(
        client,
        organization_id,
        test_database_url,
        filename="alpha.pdf",
        vendor="Alpha Supplies",
        number="ALPHA-1",
    )
    await _create_document(
        client,
        organization_id,
        test_database_url,
        filename="beta.pdf",
        vendor="Beta Trading",
        number="BETA-1",
    )

    response = await client.get(
        f"{BASE}/organizations/{organization_id}/approvals",
        params={"q": "alpha"},
    )

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["invoice_number"] == "ALPHA-1"


async def test_status_filter_and_pagination(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    organization_id = await create_org(client)
    for index in range(3):
        await _create_document(
            client,
            organization_id,
            test_database_url,
            number=f"P-{index}",
            age_minutes=index,
        )
    await _create_document(
        client,
        organization_id,
        test_database_url,
        number="APPROVED-1",
        status="approved",
    )
    await _create_document(
        client,
        organization_id,
        test_database_url,
        number="REVIEW-1",
        status="review_required",
    )

    first = await client.get(
        f"{BASE}/organizations/{organization_id}/approvals",
        params={"limit": 2, "offset": 0},
    )
    second = await client.get(
        f"{BASE}/organizations/{organization_id}/approvals",
        params={"limit": 2, "offset": 2},
    )
    approved = await client.get(
        f"{BASE}/organizations/{organization_id}/approvals",
        params={"status": "approved"},
    )
    all_decisions = await client.get(
        f"{BASE}/organizations/{organization_id}/approvals",
        params={"status": "all"},
    )

    assert first.json()["total"] == 3
    assert len(first.json()["items"]) == 2
    assert len(second.json()["items"]) == 1
    assert approved.json()["total"] == 1
    assert approved.json()["items"][0]["invoice_number"] == "APPROVED-1"
    assert all_decisions.json()["total"] == 4
    assert all(
        item["status"] in {"pending_approval", "approved", "rejected"}
        for item in all_decisions.json()["items"]
    )


@pytest.mark.parametrize("role", ["owner", "admin", "approver"])
async def test_decide_roles_can_read_queue(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
    role: str,
) -> None:
    client, app = storage_client
    organization_id = await create_org(client)
    await _create_document(client, organization_id, test_database_url)

    if role == "owner":
        response = await client.get(f"{BASE}/organizations/{organization_id}/approvals")
    else:
        async with client_for(app) as member:
            await _add_member(
                test_database_url,
                organization_id,
                member,
                role=role,
                email=f"{role}@example.com",
            )
            response = await member.get(f"{BASE}/organizations/{organization_id}/approvals")

    assert response.status_code == 200
    assert response.json()["total"] == 1


@pytest.mark.parametrize("role", ["reviewer", "viewer"])
async def test_non_decide_roles_receive_forbidden(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
    role: str,
) -> None:
    client, app = storage_client
    organization_id = await create_org(client)

    async with client_for(app) as member:
        await _add_member(
            test_database_url,
            organization_id,
            member,
            role=role,
            email=f"{role}@example.com",
        )
        response = await member.get(f"{BASE}/organizations/{organization_id}/approvals")

    assert response.status_code == 403


async def test_cross_organization_queue_is_hidden(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, app = storage_client
    organization_id = await create_org(client)

    async with client_for(app) as outsider:
        assert (await register(outsider, email="outsider@example.com")).status_code == 201
        response = await outsider.get(f"{BASE}/organizations/{organization_id}/approvals")

    assert response.status_code == 404
