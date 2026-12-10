"""Shared rate limiter and action-limit tests."""

import base64
import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org, upload_invoice
from tests.helpers import client_for, execute, post

from app.core.config import Settings
from app.core.errors import AppError
from app.models import RateLimitCounter
from app.services.rate_limit import RateLimiter

BASE = "/api/v1"
INTEGRATION_KEY = base64.urlsafe_b64encode(b"r" * 32).decode("ascii")


@pytest.fixture(autouse=True)
async def clean_tables(
    test_database_url: str,
    migrated_database: None,
) -> None:
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("TRUNCATE TABLE rate_limit_counters"))
        yield
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "TRUNCATE TABLE rate_limit_counters, documents, jobs, invitations, "
                    "organization_members, sessions, users, organizations "
                    "RESTART IDENTITY CASCADE"
                )
            )
    finally:
        await engine.dispose()


def _settings(*, enabled: bool = True) -> Settings:
    return Settings(
        app_env="test",
        rate_limit_enabled=enabled,
    )


async def test_shared_limiter_rejects_and_returns_retry_hint(
    db_session: AsyncSession,
) -> None:
    now = datetime(2026, 12, 10, 12, 0, 30, tzinfo=UTC)
    limiter = RateLimiter(db_session, _settings())

    await limiter.check("scope", "key", limit=2, window_seconds=60, now=now)
    await limiter.check("scope", "key", limit=2, window_seconds=60, now=now)

    with pytest.raises(AppError) as caught:
        await limiter.check("scope", "key", limit=2, window_seconds=60, now=now)

    assert caught.value.status_code == 429
    assert caught.value.code == "rate_limited"
    assert caught.value.details["retry_after_seconds"] == 30
    assert caught.value.headers == {"Retry-After": "30"}


async def test_window_resets_and_keys_are_independent(
    db_session: AsyncSession,
) -> None:
    now = datetime(2026, 12, 10, 12, 0, 0, tzinfo=UTC)
    limiter = RateLimiter(db_session, _settings())

    await limiter.check("scope", "a", limit=1, window_seconds=60, now=now)
    await limiter.check("scope", "b", limit=1, window_seconds=60, now=now)
    await limiter.check(
        "scope",
        "a",
        limit=1,
        window_seconds=60,
        now=now + timedelta(seconds=61),
    )


async def test_counter_stores_hashed_key(db_session: AsyncSession) -> None:
    await RateLimiter(db_session, _settings()).check(
        "scope",
        "user@example.com",
        limit=5,
        window_seconds=60,
    )

    counter = await db_session.scalar(select(RateLimitCounter))
    assert counter is not None
    assert counter.key_hash == hashlib.sha256(b"user@example.com").hexdigest()
    assert "user@example.com" not in counter.key_hash


async def test_disabled_limiter_does_not_write(db_session: AsyncSession) -> None:
    await RateLimiter(db_session, _settings(enabled=False)).check(
        "scope",
        "key",
        limit=0,
        window_seconds=60,
    )

    assert await db_session.scalar(select(RateLimitCounter)) is None


async def test_upload_organization_quota(
    storage_app_factory: object,
) -> None:
    app = storage_app_factory(
        rate_limit_enabled=True,
        upload_rate_limit_attempts=100,
        upload_org_quota_per_hour=1,
    )  # type: ignore[operator]
    try:
        async with client_for(app) as client:
            organization_id = await create_org(client)
            first = await upload_invoice(client, organization_id)
            second = await upload_invoice(client, organization_id)

        assert first.status_code == 201
        assert second.status_code == 429
        assert second.json()["error"]["code"] == "rate_limited"
        assert int(second.headers["retry-after"]) > 0
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_process_action_limit(
    storage_app_factory: object,
    test_database_url: str,
) -> None:
    app = storage_app_factory(
        rate_limit_enabled=True,
        process_rate_limit_attempts=1,
    )  # type: ignore[operator]
    try:
        async with client_for(app) as client:
            organization_id = await create_org(client)
            uploaded = await upload_invoice(client, organization_id)
            document_id = uploaded.json()["id"]
            await execute(
                test_database_url,
                "update documents set status='uploaded' where id=:id",
                id=uuid.UUID(document_id),
            )
            first = await post(
                client,
                f"{BASE}/documents/{document_id}/process",
            )
            second = await post(
                client,
                f"{BASE}/documents/{document_id}/process",
            )

        assert first.status_code == 202
        assert second.status_code == 429
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_review_action_limit(
    storage_app_factory: object,
    test_database_url: str,
) -> None:
    app = storage_app_factory(
        rate_limit_enabled=True,
        review_rate_limit_attempts=1,
    )  # type: ignore[operator]
    try:
        async with client_for(app) as client:
            organization_id = await create_org(client)
            uploaded = await upload_invoice(client, organization_id)
            document_id = uploaded.json()["id"]
            await execute(
                test_database_url,
                "update documents set status='review_required' where id=:id",
                id=uuid.UUID(document_id),
            )
            first = await post(
                client,
                f"{BASE}/documents/{document_id}/submit-for-approval",
                json={"version": 1},
            )
            second = await post(
                client,
                f"{BASE}/documents/{document_id}/submit-for-approval",
                json={"version": 1},
            )

        assert first.status_code == 200
        assert second.status_code == 429
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_callback_limit_before_authentication(
    auth_app_factory: object,
) -> None:
    app = auth_app_factory(
        rate_limit_enabled=True,
        callback_rate_limit_attempts=1,
    )  # type: ignore[operator]
    try:
        async with client_for(app) as client:
            first = await client.post(
                f"{BASE}/automation/callbacks/n8n",
                json={},
            )
            second = await client.post(
                f"{BASE}/automation/callbacks/n8n",
                json={},
            )

        assert first.status_code == 401
        assert second.status_code == 429
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_integration_manage_limit(
    storage_app_factory: object,
) -> None:
    app = storage_app_factory(
        rate_limit_enabled=True,
        integration_rate_limit_attempts=1,
        integration_encryption_key=INTEGRATION_KEY,
    )  # type: ignore[operator]
    body = {
        "type": "n8n",
        "name": "Limited integration",
        "webhook_url": "https://n8n.example.com/webhook/token",
        "signing_secret": "a-signing-secret-value",
    }
    try:
        async with client_for(app) as client:
            organization_id = await create_org(client)
            first = await post(
                client,
                f"{BASE}/organizations/{organization_id}/integrations",
                json=body,
            )
            second = await post(
                client,
                f"{BASE}/organizations/{organization_id}/integrations",
                json=body,
            )

        assert first.status_code == 201
        assert second.status_code == 429
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_execution_retry_limit(
    storage_app_factory: object,
) -> None:
    app = storage_app_factory(
        rate_limit_enabled=True,
        execution_retry_rate_limit_attempts=1,
    )  # type: ignore[operator]
    try:
        async with client_for(app) as client:
            organization_id = await create_org(client)
            missing = uuid.uuid4()
            first = await post(
                client,
                f"{BASE}/organizations/{organization_id}/automation/executions/{missing}/retry",
            )
            second = await post(
                client,
                f"{BASE}/organizations/{organization_id}/automation/executions/{missing}/retry",
            )

        assert first.status_code == 404
        assert second.status_code == 429
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()
