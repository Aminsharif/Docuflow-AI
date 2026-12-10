"""Review workflow service tests."""

import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models import Document, Organization, User
from app.services.reviews import DocumentReviewService


async def _document(
    session: AsyncSession,
    *,
    status: str = "review_required",
    version: int = 1,
) -> Document:
    user = User(
        email=f"review-{uuid.uuid4().hex[:8]}@example.com",
        password_hash="not-a-real-hash",
        display_name="Reviewer",
    )
    organization = Organization(
        name="Review Org",
        slug=f"review-{uuid.uuid4().hex[:8]}",
    )
    session.add_all([user, organization])
    await session.flush()

    document = Document(
        organization_id=organization.id,
        uploaded_by=user.id,
        storage_key=uuid.uuid4().hex,
        filename="invoice.pdf",
        mime_type="application/pdf",
        size_bytes=100,
        checksum="e" * 64,
        page_count=1,
        status=status,
        version=version,
    )
    session.add(document)
    await session.commit()
    return document


@pytest.mark.parametrize(
    ("role", "allowed"),
    [
        ("owner", True),
        ("admin", True),
        ("reviewer", True),
        ("approver", False),
        ("viewer", False),
    ],
)
async def test_submit_role_matrix(
    db_session: AsyncSession,
    role: str,
    allowed: bool,
) -> None:
    document = await _document(db_session)
    service = DocumentReviewService(db_session)

    if allowed:
        updated = await service.submit_for_approval(
            document.id,
            actor_role=role,
            expected_version=1,
        )
        assert updated.status == "pending_approval"
        assert updated.version == 2
    else:
        with pytest.raises(AppError) as caught:
            await service.submit_for_approval(
                document.id,
                actor_role=role,
                expected_version=1,
            )
        assert caught.value.status_code == 403
        await db_session.refresh(document)
        assert document.status == "review_required"
        assert document.version == 1


@pytest.mark.parametrize(
    ("role", "allowed"),
    [
        ("owner", True),
        ("admin", True),
        ("approver", True),
        ("reviewer", False),
        ("viewer", False),
    ],
)
async def test_approve_role_matrix(
    db_session: AsyncSession,
    role: str,
    allowed: bool,
) -> None:
    document = await _document(db_session, status="pending_approval")
    service = DocumentReviewService(db_session)

    if allowed:
        updated = await service.approve(
            document.id,
            actor_role=role,
            expected_version=1,
        )
        assert updated.status == "approved"
        assert updated.version == 2
    else:
        with pytest.raises(AppError) as caught:
            await service.approve(
                document.id,
                actor_role=role,
                expected_version=1,
            )
        assert caught.value.status_code == 403
        await db_session.refresh(document)
        assert document.status == "pending_approval"


@pytest.mark.parametrize(
    ("role", "allowed"),
    [
        ("owner", True),
        ("admin", True),
        ("approver", True),
        ("reviewer", False),
        ("viewer", False),
    ],
)
async def test_reject_role_matrix(
    db_session: AsyncSession,
    role: str,
    allowed: bool,
) -> None:
    document = await _document(db_session)
    service = DocumentReviewService(db_session)

    if allowed:
        updated = await service.reject(
            document.id,
            actor_role=role,
            expected_version=1,
        )
        assert updated.status == "rejected"
        assert updated.version == 2
    else:
        with pytest.raises(AppError) as caught:
            await service.reject(
                document.id,
                actor_role=role,
                expected_version=1,
            )
        assert caught.value.status_code == 403
        await db_session.refresh(document)
        assert document.status == "review_required"


async def test_reject_is_allowed_from_pending_approval(
    db_session: AsyncSession,
) -> None:
    document = await _document(db_session, status="pending_approval")

    updated = await DocumentReviewService(db_session).reject(
        document.id,
        actor_role="approver",
        expected_version=1,
    )

    assert updated.status == "rejected"
    assert updated.version == 2


@pytest.mark.parametrize(
    ("status", "action"),
    [
        ("uploaded", "submit"),
        ("pending_approval", "submit"),
        ("review_required", "approve"),
        ("approved", "reject"),
        ("rejected", "submit"),
    ],
)
async def test_illegal_transitions_are_rejected(
    db_session: AsyncSession,
    status: str,
    action: str,
) -> None:
    document = await _document(db_session, status=status)
    service = DocumentReviewService(db_session)
    role = "reviewer" if action == "submit" else "approver"

    with pytest.raises(AppError) as caught:
        if action == "submit":
            await service.submit_for_approval(document.id, actor_role=role, expected_version=1)
        elif action == "approve":
            await service.approve(document.id, actor_role=role, expected_version=1)
        else:
            await service.reject(document.id, actor_role=role, expected_version=1)

    assert caught.value.status_code == 409
    assert caught.value.code == "invalid_transition"
    await db_session.refresh(document)
    assert document.status == status
    assert document.version == 1


async def test_stale_document_version_is_rejected(db_session: AsyncSession) -> None:
    document = await _document(db_session)

    with pytest.raises(AppError) as caught:
        await DocumentReviewService(db_session).submit_for_approval(
            document.id,
            actor_role="reviewer",
            expected_version=2,
        )

    assert caught.value.status_code == 409
    assert caught.value.code == "version_conflict"
    assert caught.value.details == {"current_version": 1, "provided_version": 2}
    await db_session.refresh(document)
    assert document.status == "review_required"


async def test_missing_document_is_hidden(db_session: AsyncSession) -> None:
    with pytest.raises(AppError) as caught:
        await DocumentReviewService(db_session).approve(
            uuid.uuid4(),
            actor_role="approver",
            expected_version=1,
        )

    assert caught.value.status_code == 404


async def test_direct_service_call_cannot_bypass_roles(db_session: AsyncSession) -> None:
    document = await _document(db_session, status="pending_approval")

    with pytest.raises(AppError) as caught:
        await DocumentReviewService(db_session).approve(
            document.id,
            actor_role="viewer",
            expected_version=1,
        )

    assert caught.value.status_code == 403
