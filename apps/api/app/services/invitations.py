"""Organization invitations and member management."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import generate_session_token, hash_token
from app.domain.roles import INVITABLE_ROLES
from app.email import EmailSender
from app.models import Invitation, Organization, OrganizationMember, User
from app.repositories.invitations import InvitationRepository
from app.repositories.memberships import MembershipRepository
from app.repositories.organizations import OrganizationRepository
from app.repositories.users import UserRepository

logger = logging.getLogger(__name__)

_INVALID_INVITATION = "This invitation is invalid, expired or already used."


class InvitationService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        email_sender: EmailSender,
    ) -> None:
        self._db = session
        self._settings = settings
        self._email = email_sender
        self._invitations = InvitationRepository(session)
        self._memberships = MembershipRepository(session)
        self._organizations = OrganizationRepository(session)
        self._users = UserRepository(session)

    async def list(self, organization_id: uuid.UUID) -> list[Invitation]:
        return await self._invitations.list_pending(organization_id)

    async def create(
        self,
        *,
        organization: Organization,
        actor: User,
        email: str,
        role: str,
    ) -> Invitation:
        normalized_email = email.strip().lower()
        if role not in INVITABLE_ROLES:
            raise AppError(
                "invalid_role",
                "That role cannot be assigned through an invitation.",
                status_code=400,
            )
        existing_user = await self._users.get_by_email(normalized_email)
        if existing_user is not None:
            existing_member = await self._memberships.get_active(
                organization.id,
                existing_user.id,
            )
            if existing_member is not None:
                raise AppError(
                    "already_member",
                    "That person is already a member of this organization.",
                    status_code=409,
                )
        pending = await self._invitations.find_pending_for_email(
            organization.id,
            normalized_email,
        )
        if pending is not None:
            raise AppError(
                "invitation_pending",
                "An invitation is already pending for that email.",
                status_code=409,
            )

        token = generate_session_token()
        invitation = await self._invitations.create(
            organization_id=organization.id,
            email=normalized_email,
            role=role,
            token_hash=hash_token(token),
            created_by=actor.id,
            expires_at=datetime.now(UTC) + timedelta(hours=self._settings.invitation_ttl_hours),
        )
        link = f"{self._settings.app_base_url.rstrip('/')}/accept-invitation?token={token}"
        try:
            await self._email.send(
                to=normalized_email,
                subject=f"Invitation to {organization.name} on DocuFlow AI",
                text=(
                    f"Hello,\n\n{actor.display_name} invited you to join "
                    f"{organization.name} as {role}.\n\n"
                    f"Accept the invitation:\n\n{link}\n\n"
                    f"The link expires in {self._settings.invitation_ttl_hours} hours. "
                    "Sign in or create an account with this email address first, "
                    "then open the link again.\n"
                ),
            )
        except Exception:
            await self._db.rollback()
            raise AppError(
                "email_unavailable",
                "The invitation could not be emailed. Try again later.",
                status_code=503,
            ) from None

        await self._db.commit()
        await self._db.refresh(invitation)
        return invitation

    async def revoke(self, organization_id: uuid.UUID, invitation_id: uuid.UUID) -> None:
        invitation = await self._invitations.get(organization_id, invitation_id)
        if invitation is None:
            raise AppError("not_found", "Invitation not found.", status_code=404)
        if invitation.accepted_at is not None:
            raise AppError(
                "invitation_accepted",
                "This invitation has already been accepted.",
                status_code=409,
            )
        await self._db.delete(invitation)
        await self._db.commit()

    async def accept(
        self,
        token: str,
        *,
        user: User,
    ) -> tuple[Organization, OrganizationMember]:
        invitation = await self._invitations.get_by_token_hash(hash_token(token))
        if (
            invitation is None
            or invitation.accepted_at is not None
            or invitation.expires_at <= datetime.now(UTC)
        ):
            raise AppError("invalid_invitation", _INVALID_INVITATION, status_code=400)
        if invitation.email != user.email:
            raise AppError(
                "invitation_email_mismatch",
                "Sign in with the email address that received this invitation.",
                status_code=403,
            )
        organization = await self._organizations.get_by_id(invitation.organization_id)
        if organization is None:
            raise AppError("invalid_invitation", _INVALID_INVITATION, status_code=400)

        membership = await self._memberships.get(organization.id, user.id)
        if membership is None:
            membership = await self._memberships.create(
                organization_id=organization.id,
                user_id=user.id,
                role=invitation.role,
                joined_at=datetime.now(UTC),
            )
        else:
            membership.role = invitation.role
            membership.status = "active"
            if membership.joined_at is None:
                membership.joined_at = datetime.now(UTC)

        invitation.accepted_at = datetime.now(UTC)
        await self._db.commit()
        await self._db.refresh(membership)
        return organization, membership


class MemberService:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session
        self._memberships = MembershipRepository(session)

    async def update_role(
        self,
        *,
        organization_id: uuid.UUID,
        actor_role: str,
        target_user_id: uuid.UUID,
        role: str,
    ) -> OrganizationMember:
        if role not in INVITABLE_ROLES:
            raise AppError(
                "invalid_role",
                "Members cannot be promoted to owner through this endpoint.",
                status_code=400,
            )
        membership = await self._memberships.get(organization_id, target_user_id)
        if membership is None:
            raise AppError("not_found", "Member not found.", status_code=404)
        if membership.role == "owner":
            raise AppError(
                "owner_protected",
                "The organization owner cannot be changed here.",
                status_code=403,
            )
        if actor_role not in {"owner", "admin"}:
            raise AppError(
                "forbidden",
                "You do not have permission to manage members.",
                status_code=403,
            )
        membership.role = role
        await self._db.commit()
        await self._db.refresh(membership)
        return membership

    async def remove(
        self,
        *,
        organization_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        actor_role: str,
        target_user_id: uuid.UUID,
    ) -> None:
        membership = await self._memberships.get(organization_id, target_user_id)
        if membership is None:
            raise AppError("not_found", "Member not found.", status_code=404)
        if membership.role == "owner":
            if actor_role != "owner":
                raise AppError(
                    "owner_protected",
                    "Only an owner can remove another owner.",
                    status_code=403,
                )
            owners = await self._memberships.count_owners(organization_id)
            if owners <= 1:
                raise AppError(
                    "owner_protected",
                    "The last owner cannot be removed.",
                    status_code=409,
                )
        if membership.user_id == actor_user_id:
            raise AppError(
                "cannot_remove_self",
                "Use organization settings to leave instead.",
                status_code=409,
            )
        await self._db.delete(membership)
        await self._db.commit()
