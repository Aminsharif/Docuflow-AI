"""Document list, detail and download tests."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org, make_pdf, upload_invoice
from tests.helpers import (
    client_for,
    execute,
    register,
    request_with_csrf,
    scalar,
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
                    "TRUNCATE TABLE documents, jobs, invitations, organization_members, "
                    "sessions, users, organizations RESTART IDENTITY CASCADE"
                )
            )
    finally:
        await engine.dispose()


async def _setup_two_documents(
    client: AsyncClient,
) -> tuple[str, str, str, bytes]:
    organization_id = await create_org(client)
    pdf = make_pdf(1)
    first = await upload_invoice(client, organization_id, data=pdf)
    second = await upload_invoice(client, organization_id, data=make_pdf(2))
    assert first.status_code == 201
    assert second.status_code == 201
    return (
        organization_id,
        str(first.json()["id"]),
        str(second.json()["id"]),
        pdf,
    )


async def test_list_and_detail(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    organization_id, first_id, second_id, _ = await _setup_two_documents(client)

    listing = await client.get(f"/api/v1/organizations/{organization_id}/documents")

    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 2
    assert {item["id"] for item in body["items"]} == {first_id, second_id}
    assert all(item["status"] == "queued" for item in body["items"])

    detail = await client.get(f"/api/v1/documents/{first_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == first_id
    assert detail.json()["organization_id"] == organization_id
    assert detail.json()["page_count"] == 1


async def test_list_pagination_and_status_filter(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    organization_id, first_id, second_id, _ = await _setup_two_documents(client)

    page_one = await client.get(
        f"/api/v1/organizations/{organization_id}/documents",
        params={"limit": 1, "offset": 0, "status": "queued"},
    )
    page_two = await client.get(
        f"/api/v1/organizations/{organization_id}/documents",
        params={"limit": 1, "offset": 1, "status": "queued"},
    )

    assert page_one.status_code == 200
    assert page_one.json()["total"] == 2
    assert len(page_one.json()["items"]) == 1
    assert page_two.status_code == 200
    assert len(page_two.json()["items"]) == 1
    assert page_one.json()["items"][0]["id"] != page_two.json()["items"][0]["id"]
    assert {page_one.json()["items"][0]["id"], page_two.json()["items"][0]["id"]} == {
        first_id,
        second_id,
    }

    approved = await client.get(
        f"/api/v1/organizations/{organization_id}/documents",
        params={"status": "approved"},
    )
    assert approved.status_code == 200
    assert approved.json()["total"] == 0

    invalid = await client.get(
        f"/api/v1/organizations/{organization_id}/documents",
        params={"status": "not-a-status"},
    )
    assert invalid.status_code == 422


async def test_list_search_and_date_filters(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    organization_id = await create_org(client)
    await upload_invoice(client, organization_id, filename="acme-invoice.pdf")
    await upload_invoice(client, organization_id, filename="other.pdf")

    search = await client.get(
        f"/api/v1/organizations/{organization_id}/documents",
        params={"q": "acme"},
    )
    assert search.status_code == 200
    assert search.json()["total"] == 1
    assert search.json()["items"][0]["filename"] == "acme-invoice.pdf"

    tomorrow = (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
    today = datetime.now(UTC).date().isoformat()
    dated = await client.get(
        f"/api/v1/organizations/{organization_id}/documents",
        params={"date_from": today, "date_to": tomorrow},
    )
    assert dated.status_code == 200
    assert dated.json()["total"] == 2

    old = await client.get(
        f"/api/v1/organizations/{organization_id}/documents",
        params={"date_to": (date.today() - timedelta(days=1)).isoformat()},
    )
    assert old.status_code == 200
    assert old.json()["total"] == 0


async def test_cross_organization_document_access_is_hidden(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, app = storage_client
    organization_id, document_id, _, _ = await _setup_two_documents(client)

    async with client_for(app) as outsider:
        assert (await register(outsider, email="outsider@example.com")).status_code == 201

        list_response = await outsider.get(f"/api/v1/organizations/{organization_id}/documents")
        detail_response = await outsider.get(f"/api/v1/documents/{document_id}")
        content_response = await outsider.get(f"/api/v1/documents/{document_id}/content")
        url_response = await request_with_csrf(
            outsider,
            "POST",
            f"/api/v1/documents/{document_id}/download-url",
        )

    assert list_response.status_code == 404
    assert detail_response.status_code == 404
    assert content_response.status_code == 404
    assert url_response.status_code == 404


async def test_viewer_can_read_and_download(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, document_id, _, pdf = await _setup_two_documents(client)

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

        listing = await viewer.get(f"/api/v1/organizations/{organization_id}/documents")
        detail = await viewer.get(f"/api/v1/documents/{document_id}")
        content = await viewer.get(f"/api/v1/documents/{document_id}/content")
        download = await request_with_csrf(
            viewer,
            "POST",
            f"/api/v1/documents/{document_id}/download-url",
        )

    assert listing.status_code == 200
    assert listing.json()["total"] == 2
    assert detail.status_code == 200
    assert content.status_code == 200
    assert content.content == pdf
    assert download.status_code == 200


async def test_download_url_and_content_local_mode(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    _, document_id, _, pdf = await _setup_two_documents(client)

    download = await request_with_csrf(
        client,
        "POST",
        f"/api/v1/documents/{document_id}/download-url",
    )

    assert download.status_code == 200
    body = download.json()
    assert body["mode"] == "authenticated"
    assert body["expires_in_seconds"] is None
    assert body["url"] == f"/api/v1/documents/{document_id}/content"

    content = await client.get(body["url"])
    assert content.status_code == 200
    assert content.content == pdf
    assert content.headers["content-type"] == "application/pdf"
    assert "attachment" in content.headers["content-disposition"]
    assert content.headers["cache-control"] == "private, no-store"
    assert content.headers["x-content-type-options"] == "nosniff"


async def test_download_url_presigned_mode(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, app = storage_client
    _, document_id, _, _ = await _setup_two_documents(client)

    class PresigningStorage:
        async def presigned_get_url(
            self,
            key: str,
            *,
            expires_in: int | None = None,
        ) -> str:
            return f"https://r2.example/{key}?expires={expires_in}"

    app.state.storage = PresigningStorage()

    response = await request_with_csrf(
        client,
        "POST",
        f"/api/v1/documents/{document_id}/download-url",
    )

    assert response.status_code == 200
    assert response.json()["mode"] == "presigned"
    assert response.json()["url"].startswith("https://r2.example/")
    assert response.json()["expires_in_seconds"] == 300


async def test_content_requires_authentication(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, app = storage_client
    _, document_id, _, _ = await _setup_two_documents(client)

    async with client_for(app) as anonymous:
        response = await anonymous.get(f"/api/v1/documents/{document_id}/content")

    assert response.status_code == 401


async def test_content_missing_object_returns_not_found(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    _, document_id, _, _ = await _setup_two_documents(client)
    storage_key = await scalar(
        test_database_url,
        "select storage_key from documents where id = :id",
        id=uuid.UUID(document_id),
    )
    await app.state.storage.delete(storage_key)

    response = await client.get(f"/api/v1/documents/{document_id}/content")

    assert response.status_code == 404


async def test_content_disposition_encodes_filename(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    organization_id = await create_org(client)
    uploaded = await upload_invoice(
        client,
        organization_id,
        filename="Rechnung ü.pdf",
    )
    assert uploaded.status_code == 201
    document_id = uploaded.json()["id"]

    content = await client.get(f"/api/v1/documents/{document_id}/content")

    assert content.status_code == 200
    disposition = content.headers["content-disposition"]
    assert "filename*=UTF-8''Rechnung%20%C3%BC.pdf" in disposition


async def test_content_inline_disposition_for_preview(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    organization_id = await create_org(client)
    uploaded = await upload_invoice(client, organization_id)
    document_id = uploaded.json()["id"]

    content = await client.get(
        f"/api/v1/documents/{document_id}/content",
        params={"disposition": "inline"},
    )

    assert content.status_code == 200
    assert content.headers["content-disposition"].startswith("inline;")
    assert "frame-ancestors 'self'" in content.headers["content-security-policy"]

    invalid = await client.get(
        f"/api/v1/documents/{document_id}/content",
        params={"disposition": "download"},
    )
    assert invalid.status_code == 422


async def test_nonexistent_document_is_not_found(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    client, _ = storage_client
    await create_org(client)

    response = await client.get(f"/api/v1/documents/{uuid.uuid4()}")

    assert response.status_code == 404
