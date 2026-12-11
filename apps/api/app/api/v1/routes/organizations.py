"""Organization and membership routes."""

import uuid
from datetime import UTC, datetime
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
from app.email import EmailSender
from app.models import Invitation, Organization, OrganizationMember, User
from app.repositories.organizations import OrganizationRepository
from app.repositories.users import UserRepository
from app.schemas.invitations import (
    InvitationCreate,
    InvitationListResponse,
    InvitationResponse,
)
from app.schemas.organizations import (
    MemberListResponse,
    MemberResponse,
    MemberRoleUpdate,
    OrganizationCreate,
    OrganizationListResponse,
    OrganizationResponse,
    OrganizationUpdate,
)
from app.services.demo import DemoService
from app.services.invitations import InvitationService, MemberService
from app.services.organizations import OrganizationService

router = APIRouter(prefix="/organizations", tags=["organizations"])


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _email_sender(request: Request) -> EmailSender:
    return cast(EmailSender, request.app.state.email_sender)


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


def _invitation_response(invitation: Invitation) -> InvitationResponse:
    if invitation.accepted_at is not None:
        status_value = "accepted"
    elif invitation.expires_at <= datetime.now(UTC):
        status_value = "expired"
    else:
        status_value = "pending"
    return InvitationResponse(
        id=invitation.id,
        email=invitation.email,
        role=invitation.role,
        status=status_value,
        expires_at=invitation.expires_at,
        accepted_at=invitation.accepted_at,
        created_at=invitation.created_at,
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


@router.patch(
    "/{organization_id}/members/{user_id}",
    response_model=MemberResponse,
    summary="Change a member role",
)
async def update_member_role(
    user_id: uuid.UUID,
    payload: MemberRoleUpdate,
    context: OrgManage,
    session: DbSession,
) -> MemberResponse:
    membership = await MemberService(session).update_role(
        organization_id=context.organization.id,
        actor_role=context.membership.role,
        target_user_id=user_id,
        role=payload.role,
    )
    user = await UserRepository(session).get_by_id(user_id)
    if user is None:
        raise AppError("not_found", "Member not found.", status_code=404)
    return _member_response(membership, user)


@router.delete(
    "/{organization_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a member",
)
async def remove_member(
    user_id: uuid.UUID,
    context: OrgManage,
    session: DbSession,
) -> Response:
    await MemberService(session).remove(
        organization_id=context.organization.id,
        actor_user_id=context.user.id,
        actor_role=context.membership.role,
        target_user_id=user_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{organization_id}/invitations",
    response_model=InvitationListResponse,
    summary="List pending invitations",
)
async def list_invitations(
    request: Request,
    context: OrgManage,
    session: DbSession,
) -> InvitationListResponse:
    invitations = await InvitationService(
        session,
        _settings(request),
        _email_sender(request),
    ).list(context.organization.id)
    return InvitationListResponse(
        items=[_invitation_response(invitation) for invitation in invitations]
    )


@router.post(
    "/{organization_id}/invitations",
    response_model=InvitationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Invite a member",
)
async def create_invitation(
    payload: InvitationCreate,
    request: Request,
    context: OrgManage,
    session: DbSession,
) -> InvitationResponse:
    if context.organization.settings_json.get("demo"):
        raise AppError(
            "demo_action_disabled",
            "Invitations are disabled in the public demo.",
            status_code=403,
        )
    invitation = await InvitationService(
        session,
        _settings(request),
        _email_sender(request),
    ).create(
        organization=context.organization,
        actor=context.user,
        email=str(payload.email),
        role=payload.role,
    )
    return _invitation_response(invitation)


@router.delete(
    "/{organization_id}/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke an invitation",
)
async def revoke_invitation(
    invitation_id: uuid.UUID,
    request: Request,
    context: OrgManage,
    session: DbSession,
) -> Response:
    if context.organization.settings_json.get("demo"):
        raise AppError(
            "demo_action_disabled",
            "Invitations are disabled in the public demo.",
            status_code=403,
        )
    await InvitationService(
        session,
        _settings(request),
        _email_sender(request),
    ).revoke(context.organization.id, invitation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
