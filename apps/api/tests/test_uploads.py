"""Secure invoice upload tests."""

import base64
import hashlib
import uuid

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org, make_pdf, upload_invoice
from tests.helpers import client_for, execute, register, scalar

from app.services.file_validation import detect_mime_type

PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)


@pytest.fixture(autouse=True)
async def clean_document_tables(
    test_database_url: str,
    migrated_database: None,
) -> None:
    yield
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "TRUNCATE TABLE rate_limit_counters, documents, jobs, "
                    "invitations, organization_members, sessions, users, organizations "
                    "RESTART IDENTITY CASCADE"
                )
            )
    finally:
        await engine.dispose()


async def _create_org(client: AsyncClient, email: str = "owner@example.com") -> str:
    return await create_org(client, email=email)


async def _upload(
    client: AsyncClient,
    organization_id: str,
    data: bytes,
    *,
    filename: str = "invoice.pdf",
    mime_type: str = "application/pdf",
) -> object:
    return await upload_invoice(
        client,
        organization_id,
        data=data,
        filename=filename,
        mime_type=mime_type,
    )


def test_detect_mime_type_signatures() -> None:
    assert detect_mime_type(b"%PDF-1.7") == "application/pdf"
    assert detect_mime_type(b"\xff\xd8\xff\xe0") == "image/jpeg"
    assert detect_mime_type(PNG_BYTES) == "image/png"
    assert detect_mime_type(b"not a document") is None


async def test_upload_stores_private_object_and_document(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id = await _create_org(client)
    pdf = make_pdf(1)

    response = await _upload(client, organization_id, pdf)

    assert response.status_code == 201
    body = response.json()
    assert body["filename"] == "invoice.pdf"
    assert body["mime_type"] == "application/pdf"
    assert body["size_bytes"] == len(pdf)
    assert body["checksum"] == hashlib.sha256(pdf).hexdigest()
    assert body["page_count"] == 1
    assert body["status"] == "queued"
    assert body["version"] == 1
    assert "storage_key" not in body

    storage_key = await scalar(
        test_database_url,
        "select storage_key from documents where id = :id",
        id=uuid.UUID(body["id"]),
    )
    assert isinstance(storage_key, str)
    assert storage_key.endswith(".pdf")
    assert storage_key != "invoice.pdf"

    storage = app.state.storage
    assert await storage.exists(storage_key)
    assert await storage.get(storage_key) == pdf


async def test_upload_sanitizes_filename(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    organization_id = await _create_org(client)

    response = await _upload(
        client,
        organization_id,
        make_pdf(1),
        filename="../../evil invoice.pdf",
    )

    assert response.status_code == 201
    assert response.json()["filename"] == "evil invoice.pdf"


async def test_upload_rejects_unsupported_extension(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    organization_id = await _create_org(client)

    response = await _upload(
        client,
        organization_id,
        make_pdf(1),
        filename="invoice.txt",
        mime_type="text/plain",
    )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_file_type"


async def test_upload_rejects_declared_mime_mismatch(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    organization_id = await _create_org(client)

    response = await _upload(
        client,
        organization_id,
        make_pdf(1),
        filename="invoice.pdf",
        mime_type="text/plain",
    )

    assert response.status_code == 415


async def test_upload_rejects_magic_byte_mismatch(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    organization_id = await _create_org(client)

    response = await _upload(client, organization_id, b"not really a pdf")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_file"


async def test_upload_rejects_empty_file(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    organization_id = await _create_org(client)

    response = await _upload(client, organization_id, b"")

    assert response.status_code == 422


async def test_upload_requires_csrf(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    organization_id = await _create_org(client)

    response = await client.post(
        f"/api/v1/organizations/{organization_id}/documents",
        files={"file": ("invoice.pdf", make_pdf(1), "application/pdf")},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


async def test_viewer_cannot_upload(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id = await _create_org(client)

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

        response = await _upload(viewer, organization_id, make_pdf(1))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


async def test_cross_organization_upload_is_hidden(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, app = storage_client
    organization_id = await _create_org(client)

    async with client_for(app) as outsider:
        assert (await register(outsider, email="outsider@example.com")).status_code == 201
        response = await _upload(outsider, organization_id, make_pdf(1))

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_upload_size_limit(
    storage_app_factory: object,
) -> None:
    app = storage_app_factory(max_upload_mb=1)  # type: ignore[operator]
    try:
        async with client_for(app) as client:
            organization_id = await _create_org(client)
            oversized = b"%PDF-1.7\n" + (b"0" * (1024 * 1024))

            response = await _upload(client, organization_id, oversized)

        assert response.status_code == 413
        assert response.json()["error"]["code"] == "file_too_large"
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_upload_page_limit(
    storage_app_factory: object,
) -> None:
    app = storage_app_factory(max_pages=2)  # type: ignore[operator]
    try:
        async with client_for(app) as client:
            organization_id = await _create_org(client)

            response = await _upload(client, organization_id, make_pdf(3))

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "page_limit_exceeded"
        assert response.json()["error"]["details"]["page_count"] == 3
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_upload_rate_limit(
    storage_app_factory: object,
) -> None:
    app = storage_app_factory(
        upload_rate_limit_attempts=1,
        rate_limit_enabled=True,
    )  # type: ignore[operator]
    try:
        async with client_for(app) as client:
            organization_id = await _create_org(client)

            first = await _upload(client, organization_id, make_pdf(1))
            second = await _upload(client, organization_id, make_pdf(1))

        assert first.status_code == 201
        assert second.status_code == 429
        assert second.json()["error"]["code"] == "rate_limited"
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()
