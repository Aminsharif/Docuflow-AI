"""Organization integration configuration with encrypted secrets."""

import hashlib
import hmac
import ipaddress
import json
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.integrations.crypto import (
    IntegrationCrypto,
    IntegrationCryptoError,
)
from app.models import Integration
from app.schemas.integrations import (
    IntegrationCreate,
    IntegrationResponse,
    IntegrationUpdate,
)

_MASK = "••••••••"


class IntegrationService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._db = session
        self._settings = settings
        self._transport = transport

    async def list_for_organization(
        self,
        organization_id: uuid.UUID,
    ) -> list[IntegrationResponse]:
        integrations = (
            await self._db.scalars(
                select(Integration)
                .where(Integration.organization_id == organization_id)
                .order_by(Integration.created_at.asc(), Integration.id.asc())
            )
        ).all()
        return [self._response(integration) for integration in integrations]

    async def get(
        self,
        organization_id: uuid.UUID,
        integration_id: uuid.UUID,
    ) -> IntegrationResponse:
        return self._response(await self._get(organization_id, integration_id))

    async def create(
        self,
        organization_id: uuid.UUID,
        payload: IntegrationCreate,
    ) -> IntegrationResponse:
        webhook_url = self._validate_url(str(payload.webhook_url))
        encrypted = self._crypto().encrypt(
            {
                "webhook_url": webhook_url,
                "signing_secret": payload.signing_secret,
            }
        )
        integration = Integration(
            organization_id=organization_id,
            type=payload.type,
            name=payload.name,
            encrypted_config_reference=encrypted,
            status="unverified",
        )
        self._db.add(integration)
        try:
            await self._db.commit()
        except IntegrityError as exc:
            await self._db.rollback()
            raise AppError(
                "integration_name_conflict",
                "An integration with this name already exists.",
                status_code=409,
            ) from exc
        await self._db.refresh(integration)
        return self._response(integration)

    async def update(
        self,
        organization_id: uuid.UUID,
        integration_id: uuid.UUID,
        payload: IntegrationUpdate,
    ) -> IntegrationResponse:
        integration = await self._get(organization_id, integration_id)
        config = self._decrypt(integration)
        if payload.webhook_url is not None:
            config["webhook_url"] = self._validate_url(str(payload.webhook_url))
        if payload.signing_secret is not None:
            config["signing_secret"] = payload.signing_secret
        if payload.name is not None:
            integration.name = payload.name
        integration.encrypted_config_reference = self._crypto().encrypt(config)
        integration.status = "unverified"
        integration.last_test_error = None
        try:
            await self._db.commit()
        except IntegrityError as exc:
            await self._db.rollback()
            raise AppError(
                "integration_name_conflict",
                "An integration with this name already exists.",
                status_code=409,
            ) from exc
        await self._db.refresh(integration)
        return self._response(integration)

    async def test_connection(
        self,
        organization_id: uuid.UUID,
        integration_id: uuid.UUID,
    ) -> IntegrationResponse:
        integration = await self._get(organization_id, integration_id)
        config = self._decrypt(integration)
        webhook_url = self._validate_url(str(config.get("webhook_url", "")))
        signing_secret = config.get("signing_secret")

        error: str | None = None
        if not isinstance(signing_secret, str) or not signing_secret:
            integration.status = "error"
            error = "The integration signing secret is unavailable."
        else:
            try:
                body = json.dumps(
                    {
                        "event_type": "integration.test",
                        "integration_id": str(integration.id),
                        "message": "DocuFlow connection test",
                    },
                    separators=(",", ":"),
                    ensure_ascii=False,
                ).encode("utf-8")
                timestamp = str(int(datetime.now(UTC).timestamp()))
                signature = hmac.new(
                    signing_secret.encode("utf-8"),
                    b"v1." + timestamp.encode("ascii") + b"." + body,
                    hashlib.sha256,
                ).hexdigest()
                async with httpx.AsyncClient(
                    timeout=self._settings.integration_test_timeout_seconds,
                    follow_redirects=False,
                    transport=self._transport,
                ) as client:
                    response = await client.post(
                        webhook_url,
                        content=body,
                        headers={
                            "Content-Type": "application/json",
                            "X-DocuFlow-Timestamp": timestamp,
                            "X-DocuFlow-Signature": f"v1={signature}",
                            "User-Agent": "DocuFlow-Test/1.0",
                        },
                    )
                if 200 <= response.status_code < 300:
                    integration.status = "active"
                    others = (
                        await self._db.scalars(
                            select(Integration).where(
                                Integration.organization_id == organization_id,
                                Integration.id != integration.id,
                                Integration.status == "active",
                            )
                        )
                    ).all()
                    for other in others:
                        other.status = "disabled"
                else:
                    integration.status = "error"
                    error = f"Endpoint returned HTTP {response.status_code}."
            except httpx.HTTPError:
                integration.status = "error"
                error = "The integration endpoint could not be reached."

        integration.last_tested_at = datetime.now(UTC)
        integration.last_test_error = error
        await self._db.commit()
        await self._db.refresh(integration)
        return self._response(integration)

    async def _get(
        self,
        organization_id: uuid.UUID,
        integration_id: uuid.UUID,
    ) -> Integration:
        integration = await self._db.scalar(
            select(Integration).where(
                Integration.id == integration_id,
                Integration.organization_id == organization_id,
            )
        )
        if integration is None:
            raise AppError("not_found", "Integration not found.", status_code=404)
        return integration

    def _crypto(self) -> IntegrationCrypto:
        if not self._settings.integration_encryption_key:
            raise AppError(
                "encryption_not_configured",
                "Integration encryption is not configured.",
                status_code=503,
            )
        try:
            return IntegrationCrypto(self._settings.integration_encryption_key)
        except IntegrationCryptoError as exc:
            raise AppError(
                "encryption_not_configured",
                "Integration encryption is not configured correctly.",
                status_code=503,
            ) from exc

    def _decrypt(self, integration: Integration) -> dict[str, Any]:
        try:
            return self._crypto().decrypt(integration.encrypted_config_reference)
        except IntegrationCryptoError as exc:
            raise AppError(
                "integration_config_invalid",
                "The integration configuration could not be decrypted.",
                status_code=409,
            ) from exc

    def _response(self, integration: Integration) -> IntegrationResponse:
        try:
            config = self._crypto().decrypt(integration.encrypted_config_reference)
            masked_url = _mask_url(str(config.get("webhook_url", "")))
        except (IntegrationCryptoError, AppError):
            masked_url = "unavailable"
        return IntegrationResponse(
            id=integration.id,
            type=integration.type,
            name=integration.name,
            status=integration.status,
            webhook_url_masked=masked_url,
            signing_secret_masked=_MASK,
            signing_secret_set=True,
            last_tested_at=integration.last_tested_at,
            last_test_error=integration.last_test_error,
            created_at=integration.created_at,
            updated_at=integration.updated_at,
        )

    def _validate_url(self, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in {"https", "http"} or not parts.hostname:
            raise AppError(
                "invalid_webhook_url",
                "Webhook URL must be an absolute http(s) URL.",
                status_code=422,
            )
        if parts.username is not None or parts.password is not None:
            raise AppError(
                "invalid_webhook_url",
                "Webhook URL must not contain credentials.",
                status_code=422,
            )
        if self._settings.is_production:
            if parts.scheme != "https":
                raise AppError(
                    "invalid_webhook_url",
                    "Webhook URL must use HTTPS in production.",
                    status_code=422,
                )
            try:
                address = ipaddress.ip_address(parts.hostname)
            except ValueError:
                address = None
            if address is not None and not address.is_global:
                raise AppError(
                    "invalid_webhook_url",
                    "Webhook URL must not target a private address.",
                    status_code=422,
                )
        return value


def _mask_url(value: str) -> str:
    parts = urlsplit(value)
    host = parts.hostname or ""
    port = f":{parts.port}" if parts.port else ""
    path = parts.path.rstrip("/")
    if path:
        segments = path.split("/")
        if segments[-1]:
            segments[-1] = "****"
        path = "/".join(segments)
    query = "?****" if parts.query else ""
    return f"{parts.scheme}://{host}{port}{path}{query}"
