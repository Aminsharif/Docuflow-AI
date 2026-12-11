"""Organization integration configuration routes."""

import uuid
from typing import cast

from fastapi import APIRouter, Request, status

from app.api.deps import (
    CurrentAuth,
    DbSession,
    OrgIntegrationsManage,
    OrgIntegrationsRead,
)
from app.core.config import Settings
from app.schemas.integrations import (
    IntegrationCreate,
    IntegrationListResponse,
    IntegrationResponse,
    IntegrationUpdate,
)
from app.services.demo import DemoService
from app.services.integrations import IntegrationService
from app.services.rate_limit import RateLimiter

router = APIRouter(tags=["integrations"])


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _service(request: Request, session: DbSession) -> IntegrationService:
    return IntegrationService(session, _settings(request))


async def _enforce_manage_limit(
    request: Request,
    context: OrgIntegrationsManage,
    auth: CurrentAuth,
    session: DbSession,
) -> None:
    settings = _settings(request)
    await DemoService(session, settings).assert_not_demo(
        auth.session.id,
        code="demo_integrations_disabled",
        message="Integration configuration is disabled in the public demo.",
    )
    await RateLimiter(session, settings).check(
        "integrations.manage",
        f"{context.organization.id}:{context.user.id}",
        limit=settings.integration_rate_limit_attempts,
        window_seconds=settings.integration_rate_limit_window_seconds,
    )


@router.get(
    "/organizations/{organization_id}/integrations",
    response_model=IntegrationListResponse,
    summary="List organization integrations",
)
async def list_integrations(
    request: Request,
    context: OrgIntegrationsRead,
    session: DbSession,
) -> IntegrationListResponse:
    items = await _service(request, session).list_for_organization(context.organization.id)
    return IntegrationListResponse(items=items)


@router.get(
    "/organizations/{organization_id}/integrations/{integration_id}",
    response_model=IntegrationResponse,
    summary="Get an integration",
)
async def get_integration(
    request: Request,
    context: OrgIntegrationsRead,
    session: DbSession,
    integration_id: uuid.UUID,
) -> IntegrationResponse:
    return await _service(request, session).get(
        context.organization.id,
        integration_id,
    )


@router.post(
    "/organizations/{organization_id}/integrations",
    response_model=IntegrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an integration",
)
async def create_integration(
    request: Request,
    context: OrgIntegrationsManage,
    auth: CurrentAuth,
    session: DbSession,
    payload: IntegrationCreate,
) -> IntegrationResponse:
    await _enforce_manage_limit(request, context, auth, session)
    return await _service(request, session).create(
        context.organization.id,
        payload,
    )


@router.patch(
    "/organizations/{organization_id}/integrations/{integration_id}",
    response_model=IntegrationResponse,
    summary="Update an integration",
)
async def update_integration(
    request: Request,
    context: OrgIntegrationsManage,
    auth: CurrentAuth,
    session: DbSession,
    integration_id: uuid.UUID,
    payload: IntegrationUpdate,
) -> IntegrationResponse:
    await _enforce_manage_limit(request, context, auth, session)
    return await _service(request, session).update(
        context.organization.id,
        integration_id,
        payload,
    )


@router.post(
    "/organizations/{organization_id}/integrations/{integration_id}/test",
    response_model=IntegrationResponse,
    summary="Test an integration connection",
)
async def test_integration(
    request: Request,
    context: OrgIntegrationsManage,
    auth: CurrentAuth,
    session: DbSession,
    integration_id: uuid.UUID,
) -> IntegrationResponse:
    await _enforce_manage_limit(request, context, auth, session)
    return await _service(request, session).test_connection(
        context.organization.id,
        integration_id,
    )
