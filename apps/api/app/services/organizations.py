"""Organization domain services."""

import re
import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models import Organization, OrganizationMember, User
from app.repositories.memberships import MembershipRepository
from app.repositories.organizations import OrganizationRepository

_SLUG_SEPARATOR = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    slug = _SLUG_SEPARATOR.sub("-", value.strip().lower()).strip("-")
    return slug[:80] or "organization"


class OrganizationService:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session
        self._organizations = OrganizationRepository(session)
        self._memberships = MembershipRepository(session)

    async def create(
        self,
        owner: User,
        *,
        name: str,
        slug: str | None,
        default_currency: str,
    ) -> tuple[Organization, OrganizationMember]:
        if slug is not None and await self._organizations.slug_exists(slug):
            raise AppError(
                "slug_taken",
                "That organization slug is already in use.",
                status_code=409,
            )

        resolved_slug = slug if slug is not None else await self._unique_slug(name)

        try:
            organization = await self._organizations.create(
                name=name,
                slug=resolved_slug,
                default_currency=default_currency,
            )
            membership = await self._memberships.create(
                organization_id=organization.id,
                user_id=owner.id,
                role="owner",
                joined_at=datetime.now(UTC),
            )
            await self._db.commit()
        except IntegrityError:
            await self._db.rollback()
            raise AppError(
                "slug_taken",
                "That organization slug is already in use.",
                status_code=409,
            ) from None

        await self._db.refresh(organization)
        await self._db.refresh(membership)
        return organization, membership

    async def update(
        self,
        organization: Organization,
        *,
        name: str | None,
        default_currency: str | None,
    ) -> Organization:
        if name is not None:
            organization.name = name
        if default_currency is not None:
            organization.default_currency = default_currency
        await self._db.commit()
        await self._db.refresh(organization)
        return organization

    async def list_members(
        self,
        organization_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[tuple[OrganizationMember, User]], int]:
        return await self._memberships.list_for_organization(
            organization_id,
            limit=limit,
            offset=offset,
        )

    async def _unique_slug(self, name: str) -> str:
        base = slugify(name)
        candidate = base
        for _ in range(5):
            if not await self._organizations.slug_exists(candidate):
                return candidate
            candidate = f"{base[:70]}-{secrets.token_hex(3)}"
        raise AppError(
            "slug_taken",
            "Could not allocate a unique organization slug.",
            status_code=409,
        )
