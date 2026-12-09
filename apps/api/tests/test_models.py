"""Model constraint and relationship tests against PostgreSQL."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Invitation, Organization, OrganizationMember, User, UserSession


def _user(email: str = "owner@example.com") -> User:
    return User(email=email, password_hash="not-a-real-hash", display_name="Owner")


def _organization(slug: str = "acme") -> Organization:
    return Organization(name="Acme", slug=slug)


async def test_user_email_is_unique(db_session: AsyncSession) -> None:
    db_session.add(_user())
    await db_session.flush()

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(_user())
            await db_session.flush()


async def test_membership_is_unique_per_organization(db_session: AsyncSession) -> None:
    user = _user()
    organization = _organization()
    db_session.add_all([user, organization])
    await db_session.flush()
    db_session.add(
        OrganizationMember(organization_id=organization.id, user_id=user.id, role="owner")
    )
    await db_session.flush()

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                OrganizationMember(
                    organization_id=organization.id,
                    user_id=user.id,
                    role="viewer",
                )
            )
            await db_session.flush()


async def test_deleting_organization_cascades_members(db_session: AsyncSession) -> None:
    user = _user()
    organization = _organization()
    db_session.add_all([user, organization])
    await db_session.flush()
    db_session.add(
        OrganizationMember(organization_id=organization.id, user_id=user.id, role="owner")
    )
    await db_session.commit()

    await db_session.delete(organization)
    await db_session.flush()

    remaining = await db_session.scalar(
        select(func.count())
        .select_from(OrganizationMember)
        .where(OrganizationMember.organization_id == organization.id)
    )
    assert remaining == 0


async def test_session_token_hash_is_unique(db_session: AsyncSession) -> None:
    user = _user()
    db_session.add(user)
    await db_session.flush()
    expires_at = datetime.now(UTC) + timedelta(hours=1)
    db_session.add(UserSession(user_id=user.id, token_hash="a" * 64, expires_at=expires_at))
    await db_session.flush()

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(UserSession(user_id=user.id, token_hash="a" * 64, expires_at=expires_at))
            await db_session.flush()


async def test_invitation_rejects_owner_role(db_session: AsyncSession) -> None:
    organization = _organization()
    db_session.add(organization)
    await db_session.flush()

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                Invitation(
                    organization_id=organization.id,
                    email="invitee@example.com",
                    role="owner",
                    token_hash="b" * 64,
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                )
            )
            await db_session.flush()
