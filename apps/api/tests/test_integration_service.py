"""Integration configuration service tests."""

import base64
import hashlib
import hmac
import json
import uuid

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.models import Integration
from app.schemas.integrations import IntegrationCreate, IntegrationUpdate
from app.services.integrations import IntegrationService

KEY = base64.urlsafe_b64encode(b"i" * 32).decode("ascii")
SECRET = "super-secret-signing-key"
URL = "https://n8n.example.com/webhook/secret-token"


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": "test",
        "integration_encryption_key": KEY,
    }
    return Settings(**{**values, **overrides})  # type: ignore[arg-type]


def _payload(**overrides: object) -> IntegrationCreate:
    values: dict[str, object] = {
        "type": "n8n",
        "name": "Sandbox n8n",
        "webhook_url": URL,
        "signing_secret": SECRET,
    }
    return IntegrationCreate(**{**values, **overrides})  # type: ignore[arg-type]


async def _create_org(session: AsyncSession):
    from app.models import Organization

    organization = Organization(
        name="Integration Org",
        slug=f"integration-{uuid.uuid4().hex[:8]}",
    )
    session.add(organization)
    await session.commit()
    return organization


async def test_create_encrypts_config_and_masks_response(
    db_session: AsyncSession,
) -> None:
    organization = await _create_org(db_session)
    service = IntegrationService(db_session, _settings(integration_encryption_key=KEY))

    response = await service.create(organization.id, _payload())

    assert response.status == "unverified"
    assert response.webhook_url_masked == "https://n8n.example.com/webhook/****"
    assert response.signing_secret_masked == "••••••••"
    assert response.signing_secret_set is True
    assert SECRET not in response.model_dump_json()
    assert "secret-token" not in response.model_dump_json()

    stored = await db_session.scalar(select(Integration))
    assert stored is not None
    assert SECRET not in stored.encrypted_config_reference
    assert "secret-token" not in stored.encrypted_config_reference


async def test_list_returns_masked_entries(db_session: AsyncSession) -> None:
    organization = await _create_org(db_session)
    service = IntegrationService(db_session, _settings())
    await service.create(organization.id, _payload())

    items = await service.list_for_organization(organization.id)

    assert len(items) == 1
    assert items[0].webhook_url_masked.endswith("/****")
    assert SECRET not in items[0].model_dump_json()


async def test_duplicate_name_conflicts(db_session: AsyncSession) -> None:
    organization = await _create_org(db_session)
    service = IntegrationService(db_session, _settings())
    await service.create(organization.id, _payload())

    with pytest.raises(AppError) as caught:
        await service.create(organization.id, _payload())

    assert caught.value.status_code == 409
    assert caught.value.code == "integration_name_conflict"


async def test_update_rotates_secret_and_resets_status(
    db_session: AsyncSession,
) -> None:
    organization = await _create_org(db_session)
    service = IntegrationService(db_session, _settings())
    created = await service.create(organization.id, _payload())

    updated = await service.update(
        organization.id,
        created.id,
        IntegrationUpdate(
            name="Renamed",
            webhook_url="https://hooks.example.com/n8n/new-token",
            signing_secret="another-secret-value",
        ),
    )

    assert updated.name == "Renamed"
    assert updated.status == "unverified"
    assert updated.webhook_url_masked == "https://hooks.example.com/n8n/****"
    assert "another-secret-value" not in updated.model_dump_json()


async def test_test_connection_success_updates_status(
    db_session: AsyncSession,
) -> None:
    organization = await _create_org(db_session)
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["test_header"] = request.headers.get("X-DocuFlow-Test")
        seen["timestamp"] = request.headers.get("X-DocuFlow-Timestamp")
        seen["signature"] = request.headers.get("X-DocuFlow-Signature")
        seen["body"] = request.content
        return httpx.Response(200, json={"ok": True})

    service = IntegrationService(
        db_session,
        _settings(),
        transport=httpx.MockTransport(handler),
    )
    created = await service.create(organization.id, _payload())

    tested = await service.test_connection(organization.id, created.id)

    assert tested.status == "active"
    assert tested.last_tested_at is not None
    assert tested.last_test_error is None
    assert seen["url"] == URL
    assert seen["test_header"] is None
    payload = json.loads(seen["body"])
    assert payload["event_type"] == "integration.test"
    timestamp = seen["timestamp"]
    assert isinstance(timestamp, str)
    expected = hmac.new(
        SECRET.encode("utf-8"),
        b"v1." + timestamp.encode("ascii") + b"." + seen["body"],
        hashlib.sha256,
    ).hexdigest()
    assert seen["signature"] == f"v1={expected}"


async def test_successful_test_disables_other_active_integrations(
    db_session: AsyncSession,
) -> None:
    organization = await _create_org(db_session)
    service = IntegrationService(
        db_session,
        _settings(),
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"ok": True})),
    )
    other = await service.create(organization.id, _payload(name="Other n8n"))
    other_row = await db_session.get(Integration, other.id)
    assert other_row is not None
    other_row.status = "active"
    await db_session.commit()

    created = await service.create(organization.id, _payload(name="Primary n8n"))
    tested = await service.test_connection(organization.id, created.id)

    assert tested.status == "active"
    await db_session.refresh(other_row)
    assert other_row.status == "disabled"


async def test_test_connection_transient_failure_is_sanitized(
    db_session: AsyncSession,
) -> None:
    organization = await _create_org(db_session)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    service = IntegrationService(
        db_session,
        _settings(),
        transport=httpx.MockTransport(handler),
    )
    created = await service.create(organization.id, _payload())

    tested = await service.test_connection(organization.id, created.id)

    assert tested.status == "error"
    assert tested.last_test_error == "The integration endpoint could not be reached."
    assert "n8n.example.com" not in (tested.last_test_error or "")


async def test_test_connection_http_error_is_sanitized(
    db_session: AsyncSession,
) -> None:
    organization = await _create_org(db_session)
    service = IntegrationService(
        db_session,
        _settings(),
        transport=httpx.MockTransport(lambda request: httpx.Response(503, json={"error": "down"})),
    )
    created = await service.create(organization.id, _payload())

    tested = await service.test_connection(organization.id, created.id)

    assert tested.status == "error"
    assert tested.last_test_error == "Endpoint returned HTTP 503."


async def test_missing_encryption_key_fails_safely(
    db_session: AsyncSession,
) -> None:
    organization = await _create_org(db_session)
    service = IntegrationService(
        db_session,
        Settings(app_env="test", integration_encryption_key=None),
    )

    with pytest.raises(AppError) as caught:
        await service.create(organization.id, _payload())

    assert caught.value.status_code == 503
    assert caught.value.code == "encryption_not_configured"


async def test_cross_organization_integration_is_hidden(
    db_session: AsyncSession,
) -> None:
    organization = await _create_org(db_session)
    service = IntegrationService(db_session, _settings())
    created = await service.create(organization.id, _payload())
    other = await _create_org(db_session)

    with pytest.raises(AppError) as caught:
        await service.get(other.id, created.id)

    assert caught.value.status_code == 404


async def test_production_requires_https_and_public_host(
    db_session: AsyncSession,
) -> None:
    organization = await _create_org(db_session)
    settings = Settings(
        app_env="production",
        app_secret_key="x" * 32,
        cookie_secure=True,
        storage_backend="r2",
        r2_account_id="account",
        r2_access_key_id="access",
        r2_secret_access_key="secret",
        r2_bucket="bucket",
        integration_encryption_key=KEY,
    )
    service = IntegrationService(db_session, settings)

    with pytest.raises(AppError) as insecure:
        await service.create(
            organization.id,
            _payload(webhook_url="http://n8n.example.com/webhook/token"),
        )
    with pytest.raises(AppError) as private:
        await service.create(
            organization.id,
            _payload(webhook_url="https://127.0.0.1/webhook/token"),
        )

    assert insecure.value.code == "invalid_webhook_url"
    assert private.value.code == "invalid_webhook_url"
