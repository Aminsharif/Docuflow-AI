"""Invitation acceptance route."""

from typing import cast

from fastapi import APIRouter, Request, Response

from app.api.deps import CurrentAuth, DbSession
from app.core.config import Settings
from app.email import EmailSender
from app.schemas.invitations import AcceptInvitationRequest, InvitationAcceptResponse
from app.services.invitations import InvitationService

router = APIRouter(prefix="/invitations", tags=["invitations"])


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _email_sender(request: Request) -> EmailSender:
    return cast(EmailSender, request.app.state.email_sender)


@router.post(
    "/accept",
    response_model=InvitationAcceptResponse,
    summary="Accept an organization invitation",
)
async def accept_invitation(
    payload: AcceptInvitationRequest,
    request: Request,
    response: Response,
    auth: CurrentAuth,
    session: DbSession,
) -> InvitationAcceptResponse:
    settings = _settings(request)
    organization, membership = await InvitationService(
        session,
        settings,
        _email_sender(request),
    ).accept(payload.token, user=auth.user)
    response.set_cookie(
        key=settings.active_org_cookie_name,
        value=str(organization.id),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
        max_age=settings.session_ttl_minutes * 60,
    )
    return InvitationAcceptResponse(
        organization_id=organization.id,
        organization_name=organization.name,
        role=membership.role,
    )
