"""Organization and membership routes."""

import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import (
    CurrentAuth,
    DbSession,
    OrgManage,
    OrgMembersRead,
    OrgRead,
    Pagination,
    build_org_context,
    pagination_params,
)
from app.core.config import Settings
from app.core.errors import AppError
from app.models import Organization, OrganizationMember, User
from app.repositories.organizations import OrganizationRepository
from app.schemas.organizations import (
    MemberListResponse,
    MemberResponse,
    OrganizationCreate,
    OrganizationListResponse,
    OrganizationResponse,
    OrganizationUpdate,
)
from app.services.demo import DemoService
from app.services.organizations import OrganizationService

router = APIRouter(prefix="/organizations", tags=["organizations"])


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _organization_response(organization: Organization, role: str) -> OrganizationResponse:
    return OrganizationResponse(
        id=organization.id,
        name=organization.name,
        slug=organization.slug,
        default_currency=organization.default_currency,
        role=role,
        is_demo=bool(organization.settings_json.get("demo")),
        created_at=organization.created_at,
    )


def _member_response(membership: OrganizationMember, user: User) -> MemberResponse:
    return MemberResponse(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=membership.role,
        status=membership.status,
        joined_at=membership.joined_at,
    )


def _set_active_org_cookie(
    response: Response, organization_id: uuid.UUID, settings: Settings
) -> None:
    response.set_cookie(
        key=settings.active_org_cookie_name,
        value=str(organization_id),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
        max_age=settings.session_ttl_minutes * 60,
    )


@router.post(
    "",
    response_model=OrganizationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an organization",
)
async def create_organization(
    payload: OrganizationCreate,
    request: Request,
    response: Response,
    auth: CurrentAuth,
    session: DbSession,
) -> OrganizationResponse:
    await DemoService(session, _settings(request)).assert_not_demo(
        auth.session.id,
        code="demo_organization_disabled",
        message="Creating additional organizations is disabled in the public demo.",
    )
    service = OrganizationService(session)
    organization, membership = await service.create(
        auth.user,
        name=payload.name,
        slug=payload.slug,
        default_currency=payload.default_currency,
    )
    _set_active_org_cookie(response, organization.id, _settings(request))
    return _organization_response(organization, membership.role)


@router.get(
    "",
    response_model=OrganizationListResponse,
    summary="List the current user's organizations",
)
async def list_organizations(
    auth: CurrentAuth,
    session: DbSession,
    page: Annotated[Pagination, Depends(pagination_params)],
) -> OrganizationListResponse:
    rows, total = await OrganizationRepository(session).list_for_user(
        auth.user.id,
        limit=page.limit,
        offset=page.offset,
    )
    return OrganizationListResponse(
        items=[_organization_response(organization, role) for organization, role in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get(
    "/current",
    response_model=OrganizationResponse,
    summary="Active organization from the selection cookie",
)
async def current_organization(
    request: Request,
    auth: CurrentAuth,
    session: DbSession,
) -> OrganizationResponse:
    settings = _settings(request)
    raw = request.cookies.get(settings.active_org_cookie_name)
    if not raw:
        raise AppError(
            "no_active_organization",
            "No active organization is selected.",
            status_code=404,
        )
    try:
        organization_id = uuid.UUID(raw)
    except ValueError:
        raise AppError(
            "no_active_organization",
            "No active organization is selected.",
            status_code=404,
        ) from None

    try:
        context = await build_org_context(session, organization_id, auth.user)
    except AppError as exc:
        if exc.status_code == 404:
            raise AppError(
                "no_active_organization",
                "No active organization is selected.",
                status_code=404,
            ) from None
        raise

    return _organization_response(context.organization, context.membership.role)


@router.get(
    "/{organization_id}",
    response_model=OrganizationResponse,
    summary="Get an organization",
)
async def get_organization(context: OrgRead) -> OrganizationResponse:
    return _organization_response(context.organization, context.membership.role)


@router.patch(
    "/{organization_id}",
    response_model=OrganizationResponse,
    summary="Update an organization",
)
async def update_organization(
    payload: OrganizationUpdate,
    context: OrgManage,
    session: DbSession,
) -> OrganizationResponse:
    organization = await OrganizationService(session).update(
        context.organization,
        name=payload.name,
        default_currency=payload.default_currency,
    )
    return _organization_response(organization, context.membership.role)


@router.get(
    "/{organization_id}/members",
    response_model=MemberListResponse,
    summary="List organization members",
)
async def list_members(
    context: OrgMembersRead,
    session: DbSession,
    page: Annotated[Pagination, Depends(pagination_params)],
) -> MemberListResponse:
    rows, total = await OrganizationService(session).list_members(
        context.organization.id,
        limit=page.limit,
        offset=page.offset,
    )
    return MemberListResponse(
        items=[_member_response(membership, user) for membership, user in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post(
    "/{organization_id}/switch",
    response_model=OrganizationResponse,
    summary="Select the active organization",
)
async def switch_organization(
    request: Request,
    response: Response,
    context: OrgRead,
) -> OrganizationResponse:
    _set_active_org_cookie(response, context.organization.id, _settings(request))
    return _organization_response(context.organization, context.membership.role)
