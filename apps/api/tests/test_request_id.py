"""Request ID propagation tests."""

import pytest
from httpx import AsyncClient


async def test_valid_request_id_is_echoed(client: AsyncClient) -> None:
    response = await client.get(
        "/api/v1/health",
        headers={"X-Request-ID": "req-abc_123"},
    )

    assert response.headers["x-request-id"] == "req-abc_123"


@pytest.mark.parametrize("candidate", ["has space", "x" * 65, ""])
async def test_invalid_request_id_is_replaced(
    client: AsyncClient,
    candidate: str,
) -> None:
    response = await client.get(
        "/api/v1/health",
        headers={"X-Request-ID": candidate},
    )
    request_id = response.headers["x-request-id"]

    assert request_id != candidate
    assert len(request_id) == 36


async def test_missing_request_id_is_generated(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")

    assert len(response.headers["x-request-id"]) == 36
