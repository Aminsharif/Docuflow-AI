"""Validation endpoint tests."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org, upload_invoice
from tests.helpers import client_for, execute, post, register

from app.models import Document, Invoice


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


async def _upload(client: AsyncClient) -> tuple[str, str]:
    organization_id = await create_org(client)
    response = await upload_invoice(client, organization_id)
    assert response.status_code == 201
    return organization_id, str(response.json()["id"])


async def _insert_invoice(
    factory: async_sessionmaker[AsyncSession],
    document_id: str,
    *,
    total: Decimal = Decimal("106.00"),
) -> None:
    async with factory() as session:
        document = await session.get(Document, uuid.UUID(document_id))
        assert document is not None
        document.status = "review_required"
        document.version += 1
        invoice = await session.scalar(select(Invoice).where(Invoice.document_id == document.id))
        if invoice is None:
            session.add(
                Invoice(
                    organization_id=document.organization_id,
                    document_id=document.id,
                    document_type="invoice",
                    vendor_name="Demo Supplies Ltd",
                    invoice_number="DEMO-2026-001",
                    invoice_date=date(2026, 1, 15),
                    due_date=date(2026, 2, 14),
                    currency="USD",
                    subtotal=Decimal("100.00"),
                    tax_total=Decimal("5.00"),
                    total=total,
                    payment_terms="Net 30",
                    version=1,
                )
            )
        else:
            invoice.total = total
            invoice.version += 1
        await session.commit()


async def test_get_returns_empty_before_revalidation(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id)

    response = await client.get(f"/api/v1/documents/{document_id}/validation")

    assert response.status_code == 200
    body = response.json()
    assert body["document_id"] == document_id
    assert body["findings"] == []
    assert body["error_count"] == 0
    assert body["has_errors"] is False


async def test_revalidate_persists_and_get_reads_results(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id)

    revalidated = await post(client, f"/api/v1/documents/{document_id}/revalidate")

    assert revalidated.status_code == 200
    body = revalidated.json()
    assert body["error_count"] == 1
    assert body["has_errors"] is True
    assert body["findings"][0]["rule_code"] == "totals.arithmetic_mismatch"
    assert body["findings"][0]["expected"] == "105.00"
    assert body["findings"][0]["actual"] == "106.00"

    stored = await client.get(f"/api/v1/documents/{document_id}/validation")

    assert stored.status_code == 200
    assert stored.json() == body


async def test_revalidation_replaces_results(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id)
    first = await post(client, f"/api/v1/documents/{document_id}/revalidate")
    assert first.json()["error_count"] == 1

    await _insert_invoice(session_factory, document_id, total=Decimal("105.00"))
    second = await post(client, f"/api/v1/documents/{document_id}/revalidate")

    assert second.status_code == 200
    assert second.json()["findings"] == []
    assert (await client.get(f"/api/v1/documents/{document_id}/validation")).json()[
        "findings"
    ] == []


async def test_document_without_invoice_conflicts(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)

    fetched = await client.get(f"/api/v1/documents/{document_id}/validation")
    revalidated = await post(client, f"/api/v1/documents/{document_id}/revalidate")

    assert fetched.status_code == 409
    assert fetched.json()["error"]["code"] == "invoice_not_found"
    assert revalidated.status_code == 409
    assert revalidated.json()["error"]["code"] == "invoice_not_found"


async def test_viewer_can_read_but_not_revalidate(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id)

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
        fetched = await viewer.get(f"/api/v1/documents/{document_id}/validation")
        revalidated = await post(viewer, f"/api/v1/documents/{document_id}/revalidate")

    assert fetched.status_code == 200
    assert revalidated.status_code == 403
    assert revalidated.json()["error"]["code"] == "forbidden"


async def test_cross_organization_access_is_hidden(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client, app = storage_client
    _, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id)

    async with client_for(app) as outsider:
        assert (await register(outsider, email="outsider@example.com")).status_code == 201
        fetched = await outsider.get(f"/api/v1/documents/{document_id}/validation")
        revalidated = await post(outsider, f"/api/v1/documents/{document_id}/revalidate")

    assert fetched.status_code == 404
    assert revalidated.status_code == 404


async def test_validation_requires_authentication(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, app = storage_client
    async with client_for(app) as anonymous:
        response = await anonymous.get(f"/api/v1/documents/{uuid.uuid4()}/validation")

    assert response.status_code == 401
