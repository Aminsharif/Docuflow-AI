"""Invoice endpoint tests."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org, upload_invoice
from tests.helpers import client_for, execute, register, request_with_csrf

from app.models import Document, Invoice, InvoiceItem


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
    status: str = "review_required",
    with_invoice: bool = True,
) -> None:
    async with factory() as session:
        document = await session.get(Document, uuid.UUID(document_id))
        assert document is not None
        document.status = status
        document.version += 1
        if with_invoice:
            invoice = Invoice(
                organization_id=document.organization_id,
                document_id=document.id,
                document_type="invoice",
                vendor_name="Demo Supplies Ltd",
                vendor_tax_id="GB123",
                invoice_number="DEMO-2026-001",
                invoice_date=date(2026, 1, 15),
                due_date=date(2026, 2, 14),
                currency="USD",
                subtotal=Decimal("120.00"),
                tax_total=Decimal("6.00"),
                total=Decimal("126.00"),
                version=1,
            )
            session.add(invoice)
            await session.flush()
            session.add(
                InvoiceItem(
                    invoice_id=invoice.id,
                    position=1,
                    description="Widget",
                    quantity=Decimal("2"),
                    unit_price=Decimal("50.00"),
                    tax_rate=Decimal("5"),
                    line_total=Decimal("100.00"),
                )
            )
        await session.commit()


async def _patch(client: AsyncClient, document_id: str, body: dict[str, object]) -> object:
    return await request_with_csrf(
        client,
        "PATCH",
        f"/api/v1/documents/{document_id}/invoice",
        json=body,
    )


async def test_get_invoice_returns_decimal_strings_and_items(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id)

    response = await client.get(f"/api/v1/documents/{document_id}/invoice")

    assert response.status_code == 200
    body = response.json()
    assert body["document_id"] == document_id
    assert body["vendor_name"] == "Demo Supplies Ltd"
    assert body["subtotal"] == "120.00"
    assert body["total"] == "126.00"
    assert body["version"] == 1
    assert len(body["line_items"]) == 1
    assert body["line_items"][0]["line_total"] == "100.00"


async def test_patch_updates_invoice_and_revalidates(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id)

    response = await _patch(
        client,
        document_id,
        {"version": 1, "total": "127.00", "reason": "corrected"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["version"] == 2
    assert body["total"] == "127.00"

    validation = await client.get(f"/api/v1/documents/{document_id}/validation")
    assert validation.status_code == 200
    assert validation.json()["error_count"] == 1
    assert validation.json()["findings"][0]["rule_code"] == "totals.arithmetic_mismatch"


async def test_patch_replaces_line_items(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id)

    response = await _patch(
        client,
        document_id,
        {
            "version": 1,
            "line_items": [
                {
                    "description": "New line",
                    "quantity": "1",
                    "unit_price": "120.00",
                    "tax_rate": "5",
                    "line_total": "120.00",
                }
            ],
        },
    )

    assert response.status_code == 200
    items = response.json()["line_items"]
    assert len(items) == 1
    assert items[0]["position"] == 1
    assert items[0]["description"] == "New line"
    assert items[0]["line_total"] == "120.00"


async def test_stale_version_returns_conflict(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id)

    response = await _patch(client, document_id, {"version": 2, "total": "127.00"})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "version_conflict"
    assert response.json()["error"]["details"] == {
        "current_version": 1,
        "provided_version": 2,
    }


async def test_edit_requires_review_state(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id, status="pending_approval")

    response = await _patch(client, document_id, {"version": 1, "total": "127.00"})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"


async def test_document_without_invoice_conflicts(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)

    fetched = await client.get(f"/api/v1/documents/{document_id}/invoice")
    patched = await _patch(client, document_id, {"version": 1, "total": "127.00"})

    assert fetched.status_code == 409
    assert fetched.json()["error"]["code"] == "invoice_not_found"
    assert patched.status_code == 409
    assert patched.json()["error"]["code"] == "invoice_not_found"


async def test_invalid_patch_payload_is_rejected(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id)

    bad_currency = await _patch(client, document_id, {"version": 1, "currency": "US"})
    unknown_field = await _patch(client, document_id, {"version": 1, "typo": "x"})

    assert bad_currency.status_code == 422
    assert bad_currency.json()["error"]["code"] == "validation_error"
    assert unknown_field.status_code == 422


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


async def test_viewer_can_read_but_not_edit(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id)

    async with client_for(app) as viewer:
        await _add_member(
            test_database_url,
            organization_id,
            viewer,
            role="viewer",
            email="viewer@example.com",
        )
        fetched = await viewer.get(f"/api/v1/documents/{document_id}/invoice")
        patched = await _patch(viewer, document_id, {"version": 1, "total": "127.00"})

    assert fetched.status_code == 200
    assert patched.status_code == 403
    assert patched.json()["error"]["code"] == "forbidden"


async def test_reviewer_can_edit_but_approver_cannot(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id)

    async with client_for(app) as reviewer:
        await _add_member(
            test_database_url,
            organization_id,
            reviewer,
            role="reviewer",
            email="reviewer@example.com",
        )
        edited = await _patch(reviewer, document_id, {"version": 1, "total": "127.00"})

    assert edited.status_code == 200
    assert edited.json()["version"] == 2

    async with client_for(app) as approver:
        await _add_member(
            test_database_url,
            organization_id,
            approver,
            role="approver",
            email="approver@example.com",
        )
        denied = await _patch(approver, document_id, {"version": 2, "total": "128.00"})

    assert denied.status_code == 403


async def test_cross_organization_access_is_hidden(
    storage_client: tuple[AsyncClient, FastAPI],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    client, app = storage_client
    _, document_id = await _upload(client)
    await _insert_invoice(session_factory, document_id)

    async with client_for(app) as outsider:
        assert (await register(outsider, email="outsider@example.com")).status_code == 201
        fetched = await outsider.get(f"/api/v1/documents/{document_id}/invoice")
        patched = await _patch(outsider, document_id, {"version": 1, "total": "127.00"})

    assert fetched.status_code == 404
    assert patched.status_code == 404


async def test_invoice_routes_require_authentication(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    _, app = storage_client
    async with client_for(app) as anonymous:
        fetched = await anonymous.get(f"/api/v1/documents/{uuid.uuid4()}/invoice")

    assert fetched.status_code == 401
