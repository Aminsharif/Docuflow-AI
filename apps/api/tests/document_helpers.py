"""Shared helpers for document upload/read tests."""

import pymupdf
from httpx import AsyncClient, Response
from tests.helpers import post, register, request_with_csrf


def make_pdf(pages: int = 1) -> bytes:
    document = pymupdf.open()  # type: ignore[no-untyped-call]
    try:
        for _ in range(pages):
            document.new_page()
        return bytes(document.tobytes())
    finally:
        document.close()  # type: ignore[no-untyped-call]


async def create_org(
    client: AsyncClient,
    *,
    email: str = "owner@example.com",
    name: str = "Document Org",
) -> str:
    registered = await register(client, email=email)
    assert registered.status_code == 201
    created = await post(client, "/api/v1/organizations", json={"name": name})
    assert created.status_code == 201
    return str(created.json()["id"])


async def upload_invoice(
    client: AsyncClient,
    organization_id: str,
    *,
    data: bytes | None = None,
    filename: str = "invoice.pdf",
    mime_type: str = "application/pdf",
) -> Response:
    return await request_with_csrf(
        client,
        "POST",
        f"/api/v1/organizations/{organization_id}/documents",
        files={"file": (filename, data if data is not None else make_pdf(1), mime_type)},
    )
