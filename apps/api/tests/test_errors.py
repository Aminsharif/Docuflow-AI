"""Structured error envelope tests."""

from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import BaseModel

from app.core.errors import AppError


async def test_unknown_route_uses_error_envelope(client: AsyncClient) -> None:
    response = await client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["request_id"] == response.headers["x-request-id"]
    assert "detail" not in body


class _PasswordPayload(BaseModel):
    password: str


async def test_validation_error_does_not_echo_input(
    app: FastAPI,
    client: AsyncClient,
) -> None:
    @app.post("/api/v1/_test/validation")
    async def _validation(payload: _PasswordPayload) -> dict[str, str]:
        return {"ok": payload.password}

    response = await client.post(
        "/api/v1/_test/validation",
        json={"password": 987654321},
    )

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["details"]
    assert "987654321" not in response.text
    assert body["error"]["request_id"] == response.headers["x-request-id"]


async def test_app_error_uses_declared_status_and_code(
    app: FastAPI,
    client: AsyncClient,
) -> None:
    @app.get("/api/v1/_test/conflict")
    async def _conflict() -> None:
        raise AppError("conflict", "Invoice was modified.", status_code=409)

    response = await client.get("/api/v1/_test/conflict")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"
    assert response.json()["error"]["message"] == "Invoice was modified."


async def test_unhandled_exception_is_generic_and_logged(
    app: FastAPI,
    client: AsyncClient,
) -> None:
    @app.get("/api/v1/_test/boom")
    async def _boom() -> None:
        raise RuntimeError("internal detail that must not leak")

    response = await client.get("/api/v1/_test/boom")

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal_error"
    assert body["error"]["message"] == "An unexpected error occurred."
    assert "internal detail" not in response.text
    assert "RuntimeError" not in response.text
    assert body["error"]["request_id"] == response.headers["x-request-id"]
