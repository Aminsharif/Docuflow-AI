"""Review workflow service tests."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models import (
    Approval,
    AuditLog,
    Document,
    IdempotencyKey,
    Invoice,
    Organization,
    OutboxEvent,
    User,
)
from app.services.reviews import DocumentReviewService


async def _document(
    session: AsyncSession,
    *,
    status: str = "review_required",
    version: int = 1,
    with_invoice: bool = True,
) -> tuple[User, Organization, Document]:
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
    await session.flush()
    if with_invoice:
        session.add(
            Invoice(
                organization_id=organization.id,
                document_id=document.id,
                document_type="invoice",
                vendor_name="Demo Supplies Ltd",
                invoice_number="DEMO-2026-001",
                currency="USD",
                subtotal=100,
                tax_total=5,
                total=105,
                version=1,
            )
        )
    await session.commit()
    return user, organization, document


async def _count(session: AsyncSession, model: type[object]) -> int:
    return int(
        await session.scalar(select(func.count()).select_from(model))  # type: ignore[arg-type]
        or 0
    )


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
    user, organization, document = await _document(db_session)
    service = DocumentReviewService(db_session)

    if allowed:
        updated = await service.submit_for_approval(
            document.id,
            actor=user,
            organization_id=organization.id,
            actor_role=role,
            expected_version=1,
        )
        assert updated.status == "pending_approval"
        assert updated.version == 2
    else:
        with pytest.raises(AppError) as caught:
            await service.submit_for_approval(
                document.id,
                actor=user,
                organization_id=organization.id,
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
    user, organization, document = await _document(
        db_session,
        status="pending_approval",
    )
    service = DocumentReviewService(db_session)

    if allowed:
        updated = await service.approve(
            document.id,
            actor=user,
            organization_id=organization.id,
            actor_role=role,
            expected_version=1,
        )
        assert updated.status == "approved"
        assert updated.version == 2
    else:
        with pytest.raises(AppError) as caught:
            await service.approve(
                document.id,
                actor=user,
                organization_id=organization.id,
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
    user, organization, document = await _document(db_session)
    service = DocumentReviewService(db_session)

    if allowed:
        updated = await service.reject(
            document.id,
            actor=user,
            organization_id=organization.id,
            actor_role=role,
            expected_version=1,
        )
        assert updated.status == "rejected"
        assert updated.version == 2
    else:
        with pytest.raises(AppError) as caught:
            await service.reject(
                document.id,
                actor=user,
                organization_id=organization.id,
                actor_role=role,
                expected_version=1,
            )
        assert caught.value.status_code == 403
        await db_session.refresh(document)
        assert document.status == "review_required"


async def test_reject_is_allowed_from_pending_approval(
    db_session: AsyncSession,
) -> None:
    user, organization, document = await _document(
        db_session,
        status="pending_approval",
    )

    updated = await DocumentReviewService(db_session).reject(
        document.id,
        actor=user,
        organization_id=organization.id,
        actor_role="approver",
        expected_version=1,
    )

    assert updated.status == "rejected"
    assert updated.version == 2


async def test_approval_snapshot_and_comment_are_stored(
    db_session: AsyncSession,
) -> None:
    user, organization, document = await _document(
        db_session,
        status="pending_approval",
    )

    await DocumentReviewService(db_session).approve(
        document.id,
        actor=user,
        organization_id=organization.id,
        actor_role="approver",
        expected_version=1,
        comment="Looks correct",
        request_id="req-approval-1",
    )

    approval = await db_session.scalar(select(Approval).where(Approval.document_id == document.id))
    assert approval is not None
    assert approval.decision == "approved"
    assert approval.invoice_version == 1
    assert approval.actor_user_id == user.id
    assert approval.comment == "Looks correct"

    audit = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == document.id))
    assert audit is not None
    assert audit.action == "document.approved"
    assert audit.actor_id == user.id
    assert audit.request_id == "req-approval-1"
    assert audit.metadata_json["decision"] == "approved"
    assert audit.metadata_json["invoice_version"] == 1

    event = await db_session.scalar(
        select(OutboxEvent).where(OutboxEvent.aggregate_id == document.id)
    )
    assert event is not None
    assert event.event_type == "document.approved"
    assert event.status == "pending"
    assert event.attempts == 0
    assert event.payload_json["decision"] == "approved"
    assert event.payload_json["invoice_version"] == 1
    assert event.payload_json["comment"] == "Looks correct"
    assert event.payload_json["vendor_name"] == "Demo Supplies Ltd"
    assert event.payload_json["total"] == "105.00"


async def test_rejection_is_recorded(db_session: AsyncSession) -> None:
    user, organization, document = await _document(db_session)

    await DocumentReviewService(db_session).reject(
        document.id,
        actor=user,
        organization_id=organization.id,
        actor_role="approver",
        expected_version=1,
        comment="Wrong vendor",
    )

    approval = await db_session.scalar(select(Approval).where(Approval.document_id == document.id))
    assert approval is not None
    assert approval.decision == "rejected"
    assert approval.comment == "Wrong vendor"

    audit = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == document.id))
    assert audit is not None
    assert audit.action == "document.rejected"
    event = await db_session.scalar(
        select(OutboxEvent).where(OutboxEvent.aggregate_id == document.id)
    )
    assert event is not None
    assert event.event_type == "document.rejected"
    assert event.payload_json["decision"] == "rejected"


async def test_submit_does_not_create_an_approval(db_session: AsyncSession) -> None:
    user, organization, document = await _document(db_session)

    await DocumentReviewService(db_session).submit_for_approval(
        document.id,
        actor=user,
        organization_id=organization.id,
        actor_role="reviewer",
        expected_version=1,
    )

    assert await _count(db_session, Approval) == 0
    assert await _count(db_session, OutboxEvent) == 0
    audit = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == document.id))
    assert audit is not None
    assert audit.action == "document.submitted_for_approval"


async def test_idempotent_decision_replays_without_duplicating(
    db_session: AsyncSession,
) -> None:
    user, organization, document = await _document(
        db_session,
        status="pending_approval",
    )
    service = DocumentReviewService(db_session)

    first = await service.approve(
        document.id,
        actor=user,
        organization_id=organization.id,
        actor_role="approver",
        expected_version=1,
        comment="Approved once",
        idempotency_key="decision-key-1",
    )
    second = await service.approve(
        document.id,
        actor=user,
        organization_id=organization.id,
        actor_role="approver",
        expected_version=1,
        comment="Approved twice",
        idempotency_key="decision-key-1",
    )

    assert second == first
    assert first.version == 2
    assert await _count(db_session, Approval) == 1
    assert await _count(db_session, AuditLog) == 1
    assert await _count(db_session, OutboxEvent) == 1
    await db_session.refresh(document)
    assert document.status == "approved"
    assert document.version == 2


async def test_commit_failure_rolls_back_all_decision_rows(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, organization, document = await _document(
        db_session,
        status="pending_approval",
    )

    async def fail_commit() -> None:
        raise RuntimeError("injected commit failure")

    monkeypatch.setattr(db_session, "commit", fail_commit)

    with pytest.raises(RuntimeError, match="injected commit failure"):
        await DocumentReviewService(db_session).approve(
            document.id,
            actor=user,
            organization_id=organization.id,
            actor_role="approver",
            expected_version=1,
            comment="Will roll back",
        )

    await db_session.refresh(document)
    assert document.status == "pending_approval"
    assert document.version == 1
    assert await _count(db_session, Approval) == 0
    assert await _count(db_session, AuditLog) == 0
    assert await _count(db_session, OutboxEvent) == 0


async def test_idempotency_key_is_scoped_by_organization(
    db_session: AsyncSession,
) -> None:
    first_user, first_org, first_document = await _document(
        db_session,
        status="pending_approval",
    )
    second_user, second_org, second_document = await _document(
        db_session,
        status="pending_approval",
    )
    service = DocumentReviewService(db_session)

    await service.approve(
        first_document.id,
        actor=first_user,
        organization_id=first_org.id,
        actor_role="approver",
        expected_version=1,
        idempotency_key="shared-key",
    )
    second = await service.approve(
        second_document.id,
        actor=second_user,
        organization_id=second_org.id,
        actor_role="approver",
        expected_version=1,
        idempotency_key="shared-key",
    )

    assert second.status == "approved"
    assert await _count(db_session, Approval) == 2


async def test_idempotency_key_cannot_be_reused_for_another_action(
    db_session: AsyncSession,
) -> None:
    user, organization, document = await _document(db_session)
    service = DocumentReviewService(db_session)
    await service.submit_for_approval(
        document.id,
        actor=user,
        organization_id=organization.id,
        actor_role="reviewer",
        expected_version=1,
        idempotency_key="cross-action",
    )

    with pytest.raises(AppError) as caught:
        await service.approve(
            document.id,
            actor=user,
            organization_id=organization.id,
            actor_role="approver",
            expected_version=2,
            idempotency_key="cross-action",
        )

    assert caught.value.status_code == 409
    assert caught.value.code == "idempotency_conflict"


async def test_expired_idempotency_key_is_replaced(
    db_session: AsyncSession,
) -> None:
    user, organization, document = await _document(db_session)
    service = DocumentReviewService(db_session)
    await service.submit_for_approval(
        document.id,
        actor=user,
        organization_id=organization.id,
        actor_role="reviewer",
        expected_version=1,
        idempotency_key="expired-key",
    )
    stored = await db_session.scalar(
        select(IdempotencyKey).where(IdempotencyKey.key == "expired-key")
    )
    assert stored is not None
    stored.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db_session.commit()

    # The document is already pending, so a fresh submit fails the transition;
    # the expired row must have been removed before that check.
    with pytest.raises(AppError) as caught:
        await service.submit_for_approval(
            document.id,
            actor=user,
            organization_id=organization.id,
            actor_role="reviewer",
            expected_version=2,
            idempotency_key="expired-key",
        )

    assert caught.value.code == "invalid_transition"
    assert (
        await db_session.scalar(select(IdempotencyKey).where(IdempotencyKey.key == "expired-key"))
        is None
    )


async def test_decision_requires_an_invoice(db_session: AsyncSession) -> None:
    user, organization, document = await _document(
        db_session,
        status="pending_approval",
        with_invoice=False,
    )

    with pytest.raises(AppError) as caught:
        await DocumentReviewService(db_session).approve(
            document.id,
            actor=user,
            organization_id=organization.id,
            actor_role="approver",
            expected_version=1,
        )

    assert caught.value.status_code == 409
    assert caught.value.code == "invoice_not_found"


async def test_too_long_idempotency_key_is_rejected(
    db_session: AsyncSession,
) -> None:
    user, organization, document = await _document(db_session)

    with pytest.raises(AppError) as caught:
        await DocumentReviewService(db_session).submit_for_approval(
            document.id,
            actor=user,
            organization_id=organization.id,
            actor_role="reviewer",
            expected_version=1,
            idempotency_key="x" * 201,
        )

    assert caught.value.status_code == 400
    assert caught.value.code == "invalid_idempotency_key"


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
    user, organization, document = await _document(db_session, status=status)
    service = DocumentReviewService(db_session)
    role = "reviewer" if action == "submit" else "approver"

    with pytest.raises(AppError) as caught:
        if action == "submit":
            await service.submit_for_approval(
                document.id,
                actor=user,
                organization_id=organization.id,
                actor_role=role,
                expected_version=1,
            )
        elif action == "approve":
            await service.approve(
                document.id,
                actor=user,
                organization_id=organization.id,
                actor_role=role,
                expected_version=1,
            )
        else:
            await service.reject(
                document.id,
                actor=user,
                organization_id=organization.id,
                actor_role=role,
                expected_version=1,
            )

    assert caught.value.status_code == 409
    assert caught.value.code == "invalid_transition"
    await db_session.refresh(document)
    assert document.status == status
    assert document.version == 1


async def test_stale_document_version_is_rejected(db_session: AsyncSession) -> None:
    user, organization, document = await _document(db_session)

    with pytest.raises(AppError) as caught:
        await DocumentReviewService(db_session).submit_for_approval(
            document.id,
            actor=user,
            organization_id=organization.id,
            actor_role="reviewer",
            expected_version=2,
        )

    assert caught.value.status_code == 409
    assert caught.value.code == "version_conflict"
    assert caught.value.details == {"current_version": 1, "provided_version": 2}
    await db_session.refresh(document)
    assert document.status == "review_required"


async def test_missing_document_is_hidden(db_session: AsyncSession) -> None:
    user, organization, _ = await _document(db_session)

    with pytest.raises(AppError) as caught:
        await DocumentReviewService(db_session).approve(
            uuid.uuid4(),
            actor=user,
            organization_id=organization.id,
            actor_role="approver",
            expected_version=1,
        )

    assert caught.value.status_code == 404


async def test_direct_service_call_cannot_bypass_roles(db_session: AsyncSession) -> None:
    user, organization, document = await _document(
        db_session,
        status="pending_approval",
    )

    with pytest.raises(AppError) as caught:
        await DocumentReviewService(db_session).approve(
            document.id,
            actor=user,
            organization_id=organization.id,
            actor_role="viewer",
            expected_version=1,
        )

    assert caught.value.status_code == 403
