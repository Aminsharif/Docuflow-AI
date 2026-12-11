"""Organization invitation persistence."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Invitation


class InvitationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        organization_id: uuid.UUID,
        email: str,
        role: str,
        token_hash: str,
        created_by: uuid.UUID,
        expires_at: datetime,
    ) -> Invitation:
        row = Invitation(
            organization_id=organization_id,
            email=email,
            role=role,
            token_hash=token_hash,
            created_by=created_by,
            expires_at=expires_at,
        )
        self._session.add(row)
        await self._session.flush()
        return row

    async def get_by_token_hash(self, token_hash: str) -> Invitation | None:
        return await self._session.scalar(
            select(Invitation).where(Invitation.token_hash == token_hash)
        )

    async def get(self, organization_id: uuid.UUID, invitation_id: uuid.UUID) -> Invitation | None:
        return await self._session.scalar(
            select(Invitation).where(
                Invitation.id == invitation_id,
                Invitation.organization_id == organization_id,
            )
        )

    async def list_pending(self, organization_id: uuid.UUID) -> list[Invitation]:
        now = datetime.now(UTC)
        return list(
            (
                await self._session.scalars(
                    select(Invitation)
                    .where(
                        Invitation.organization_id == organization_id,
                        Invitation.accepted_at.is_(None),
                        Invitation.expires_at > now,
                    )
                    .order_by(Invitation.created_at.desc(), Invitation.id.desc())
                )
            ).all()
        )

    async def find_pending_for_email(
        self,
        organization_id: uuid.UUID,
        email: str,
    ) -> Invitation | None:
        now = datetime.now(UTC)
        return await self._session.scalar(
            select(Invitation).where(
                Invitation.organization_id == organization_id,
                Invitation.email == email,
                Invitation.accepted_at.is_(None),
                Invitation.expires_at > now,
            )
        )
