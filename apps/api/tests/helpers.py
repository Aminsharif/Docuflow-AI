"""Shared helpers for API tests that use cookies and CSRF."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

SESSION_COOKIE = "docuflow_session"
CSRF_COOKIE = "docuflow_csrf"
PASSWORD = "correct-horse-battery-staple"


@asynccontextmanager
async def client_for(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


async def get_csrf(client: AsyncClient) -> str:
    response = await client.get("/api/v1/auth/csrf")
    assert response.status_code == 200
    return response.json()["csrf_token"]


async def request_with_csrf(
    client: AsyncClient,
    method: str,
    path: str,
    **kwargs: Any,
) -> Response:
    token = client.cookies.get(CSRF_COOKIE)
    if not token:
        token = await get_csrf(client)
    headers = dict(kwargs.pop("headers", {}))
    headers.setdefault("X-CSRF-Token", client.cookies.get(CSRF_COOKIE) or token)
    return await client.request(method, path, headers=headers, **kwargs)


async def post(client: AsyncClient, path: str, **kwargs: Any) -> Response:
    return await request_with_csrf(client, "POST", path, **kwargs)


async def register(
    client: AsyncClient,
    *,
    email: str = "user@example.com",
    display_name: str = "Test User",
) -> Response:
    await get_csrf(client)
    return await post(
        client,
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "display_name": display_name},
    )


async def scalar(database_url: str, sql: str, **params: Any) -> Any:
    engine = create_async_engine(database_url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            return await connection.scalar(text(sql), params)
    finally:
        await engine.dispose()


async def execute(database_url: str, sql: str, **params: Any) -> None:
    engine = create_async_engine(database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(text(sql), params)
    finally:
        await engine.dispose()
