"""Organization persistence queries."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Organization, OrganizationMember


class OrganizationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, organization_id: uuid.UUID) -> Organization | None:
        return await self._session.get(Organization, organization_id)

    async def slug_exists(self, slug: str) -> bool:
        result = await self._session.scalar(
            select(func.count()).select_from(Organization).where(Organization.slug == slug)
        )
        return bool(result)

    async def create(
        self,
        *,
        name: str,
        slug: str,
        default_currency: str,
    ) -> Organization:
        organization = Organization(
            name=name,
            slug=slug,
            default_currency=default_currency,
        )
        self._session.add(organization)
        await self._session.flush()
        return organization

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[tuple[Organization, str]], int]:
        base_filter = (
            OrganizationMember.user_id == user_id,
            OrganizationMember.status == "active",
        )
        statement = (
            select(Organization, OrganizationMember.role)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(*base_filter)
            .order_by(Organization.name, Organization.id)
            .limit(limit)
            .offset(offset)
        )
        rows = (await self._session.execute(statement)).all()
        total = await self._session.scalar(
            select(func.count()).select_from(OrganizationMember).where(*base_filter)
        )
        return [(row[0], row[1]) for row in rows], int(total or 0)
