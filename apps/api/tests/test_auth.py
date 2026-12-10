"""Authentication, session and CSRF behaviour tests."""

import hashlib

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings

SESSION_COOKIE = "docuflow_session"
CSRF_COOKIE = "docuflow_csrf"
PASSWORD = "correct-horse-battery-staple"


@pytest.fixture(autouse=True)
async def clean_auth_tables(
    test_database_url: str,
    migrated_database: None,
) -> None:
    yield
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "TRUNCATE TABLE rate_limit_counters, invitations, "
                    "organization_members, sessions, users, organizations "
                    "RESTART IDENTITY CASCADE"
                )
            )
    finally:
        await engine.dispose()


async def _csrf(client: AsyncClient) -> str:
    response = await client.get("/api/v1/auth/csrf")
    assert response.status_code == 200
    return response.json()["csrf_token"]


async def _post(client: AsyncClient, path: str, **kwargs: object) -> object:
    token = client.cookies.get(CSRF_COOKIE)
    if not token:
        token = await _csrf(client)
    headers = dict(kwargs.pop("headers", {}))  # type: ignore[arg-type]
    headers.setdefault("X-CSRF-Token", client.cookies.get(CSRF_COOKIE) or token)
    return await client.post(path, headers=headers, **kwargs)  # type: ignore[arg-type]


async def _register(
    client: AsyncClient,
    *,
    email: str = "user@example.com",
    display_name: str = "Test User",
) -> object:
    await _csrf(client)
    return await _post(
        client,
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "display_name": display_name,
        },
    )


async def _scalar(database_url: str, sql: str, **params: object) -> object:
    engine = create_async_engine(database_url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            return await connection.scalar(text(sql), params)
    finally:
        await engine.dispose()


async def _execute(database_url: str, sql: str) -> None:
    engine = create_async_engine(database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(text(sql))
    finally:
        await engine.dispose()


async def test_csrf_bootstrap_sets_readable_cookie(auth_client: AsyncClient) -> None:
    response = await auth_client.get("/api/v1/auth/csrf")

    assert response.status_code == 200
    token = response.json()["csrf_token"]
    assert auth_client.cookies.get(CSRF_COOKIE) == token
    cookie_headers = "\n".join(response.headers.get_list("set-cookie")).lower()
    csrf_cookie = next(
        line for line in cookie_headers.splitlines() if line.startswith(CSRF_COOKIE + "=")
    )
    assert "httponly" not in csrf_cookie
    assert "samesite=lax" in csrf_cookie


async def test_register_creates_user_session_and_cookies(
    auth_client: AsyncClient,
    test_database_url: str,
) -> None:
    response = await _register(auth_client, email="Owner@Example.COM")

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "owner@example.com"
    assert body["email_verified_at"] is None
    assert "password" not in body
    assert "hash" not in body

    session_token = auth_client.cookies.get(SESSION_COOKIE)
    assert session_token
    cookie_headers = "\n".join(response.headers.get_list("set-cookie")).lower()
    session_cookie = next(
        line for line in cookie_headers.splitlines() if line.startswith(SESSION_COOKIE + "=")
    )
    assert "httponly" in session_cookie
    assert "samesite=lax" in session_cookie
    assert "path=/" in session_cookie

    password_hash = await _scalar(
        test_database_url,
        "select password_hash from users where email = :email",
        email="owner@example.com",
    )
    assert isinstance(password_hash, str)
    assert password_hash.startswith("$argon2")

    stored_hash = await _scalar(test_database_url, "select token_hash from sessions")
    expected = hashlib.sha256(session_token.encode("utf-8")).hexdigest()
    assert stored_hash == expected
    assert stored_hash != session_token

    me = await auth_client.get("/api/v1/users/me")
    assert me.status_code == 200
    assert me.json()["id"] == body["id"]


async def test_register_rejects_duplicate_email(auth_client: AsyncClient) -> None:
    first = await _register(auth_client)
    assert first.status_code == 201

    second = await _post(
        auth_client,
        "/api/v1/auth/register",
        json={
            "email": "user@example.com",
            "password": PASSWORD,
            "display_name": "Someone Else",
        },
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "email_taken"


async def test_state_changing_request_requires_csrf(auth_client: AsyncClient) -> None:
    response = await auth_client.post(
        "/api/v1/auth/register",
        json={
            "email": "user@example.com",
            "password": PASSWORD,
            "display_name": "Test User",
        },
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


async def test_csrf_token_mismatch_is_rejected(auth_client: AsyncClient) -> None:
    await _csrf(auth_client)
    response = await auth_client.post(
        "/api/v1/auth/register",
        json={
            "email": "user@example.com",
            "password": PASSWORD,
            "display_name": "Test User",
        },
        headers={"X-CSRF-Token": "not-the-cookie-value"},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


async def test_login_and_logout_flow(auth_client: AsyncClient) -> None:
    registered = await _register(auth_client)
    assert registered.status_code == 201

    logout = await _post(auth_client, "/api/v1/auth/logout")
    assert logout.status_code == 204
    assert (await auth_client.get("/api/v1/users/me")).status_code == 401

    wrong = await _post(
        auth_client,
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": "wrong-password-here"},
    )
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "invalid_credentials"
    assert wrong.json()["error"]["message"] == "Invalid email or password."

    login = await _post(
        auth_client,
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200
    assert login.json()["email"] == "user@example.com"
    assert (await auth_client.get("/api/v1/users/me")).status_code == 200


async def test_unknown_email_returns_generic_error(auth_client: AsyncClient) -> None:
    await _csrf(auth_client)
    response = await _post(
        auth_client,
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": PASSWORD},
    )

    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Invalid email or password."


async def test_me_requires_session(auth_client: AsyncClient) -> None:
    response = await auth_client.get("/api/v1/users/me")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_logout_revokes_session(
    auth_client: AsyncClient,
    test_database_url: str,
) -> None:
    await _register(auth_client)
    session_token = auth_client.cookies.get(SESSION_COOKIE)
    assert session_token

    logout = await _post(auth_client, "/api/v1/auth/logout")
    assert logout.status_code == 204

    revoked_at = await _scalar(test_database_url, "select revoked_at from sessions")
    assert revoked_at is not None
    assert (await auth_client.get("/api/v1/users/me")).status_code == 401


async def test_logout_all_revokes_every_session(
    auth_client: AsyncClient,
    test_database_url: str,
) -> None:
    await _register(auth_client)
    login = await _post(
        auth_client,
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200
    assert await _scalar(test_database_url, "select count(*) from sessions") == 2

    response = await _post(auth_client, "/api/v1/auth/logout-all")
    assert response.status_code == 204

    active = await _scalar(
        test_database_url,
        "select count(*) from sessions where revoked_at is null",
    )
    assert active == 0
    assert (await auth_client.get("/api/v1/users/me")).status_code == 401


async def test_expired_session_is_rejected(
    auth_client: AsyncClient,
    test_database_url: str,
) -> None:
    await _register(auth_client)
    await _execute(
        test_database_url,
        "update sessions set expires_at = now() - interval '1 minute'",
    )

    response = await auth_client.get("/api/v1/users/me")

    assert response.status_code == 401


async def test_login_is_rate_limited(
    auth_app_factory: object,
    test_database_url: str,
) -> None:
    app = auth_app_factory(
        login_rate_limit_attempts=2,
        rate_limit_enabled=True,
    )  # type: ignore[operator]
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            await _register(client)
            await _post(client, "/api/v1/auth/logout")

            for _ in range(2):
                attempt = await _post(
                    client,
                    "/api/v1/auth/login",
                    json={"email": "user@example.com", "password": "wrong-password-here"},
                )
                assert attempt.status_code == 401

            limited = await _post(
                client,
                "/api/v1/auth/login",
                json={"email": "user@example.com", "password": "wrong-password-here"},
            )
            assert limited.status_code == 429
            assert limited.json()["error"]["code"] == "rate_limited"
            assert limited.json()["error"]["details"]["retry_after_seconds"] >= 1
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_short_password_is_rejected(auth_client: AsyncClient) -> None:
    await _csrf(auth_client)
    response = await _post(
        auth_client,
        "/api/v1/auth/register",
        json={"email": "user@example.com", "password": "short", "display_name": "Test User"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_production_settings_require_safe_cookies() -> None:
    with pytest.raises(ValueError):
        Settings(
            app_env="production",
            app_secret_key="a" * 32,
            cookie_secure=False,
            database_url=None,
        )
