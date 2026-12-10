"""Document lifecycle tests."""

import uuid

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.domain.documents import (
    DocumentStatus,
    InvalidDocumentTransition,
    allowed_next_states,
    ensure_transition,
)
from app.models import Document, Organization, User
from app.services.documents import DocumentService
from app.storage.local import LocalFilesystemStorage


def test_uploaded_moves_to_queued() -> None:
    assert ensure_transition("uploaded", "queued") == DocumentStatus.QUEUED


@pytest.mark.parametrize(
    ("current", "target"),
    [
        ("uploaded", "approved"),
        ("queued", "review_required"),
        ("processing", "approved"),
        ("pending_approval", "completed"),
        ("approved", "rejected"),
        ("rejected", "queued"),
        ("completed", "queued"),
        ("automation_failed", "completed"),
    ],
)
def test_illegal_transitions_raise(current: str, target: str) -> None:
    with pytest.raises(InvalidDocumentTransition):
        ensure_transition(current, target)


def test_terminal_states_have_no_next_states() -> None:
    assert allowed_next_states("rejected") == frozenset()
    assert allowed_next_states("completed") == frozenset()


def test_unknown_status_has_no_next_states() -> None:
    assert allowed_next_states("unknown") == frozenset()
    with pytest.raises(ValueError):
        ensure_transition("unknown", "queued")


async def test_transition_updates_status_and_version(
    db_session: object,
    tmp_path: object,
) -> None:
    user = User(
        email="lifecycle@example.com",
        password_hash="not-a-real-hash",
        display_name="Lifecycle",
    )
    organization = Organization(name="Lifecycle Org", slug=f"lifecycle-{uuid.uuid4().hex[:8]}")
    db_session.add_all([user, organization])
    await db_session.flush()

    document = Document(
        organization_id=organization.id,
        uploaded_by=user.id,
        storage_key=uuid.uuid4().hex,
        filename="invoice.pdf",
        mime_type="application/pdf",
        size_bytes=10,
        checksum="a" * 64,
        page_count=1,
        status=DocumentStatus.UPLOADED.value,
    )
    db_session.add(document)
    await db_session.commit()

    service = DocumentService(
        db_session,
        Settings(app_env="test"),
        LocalFilesystemStorage(tmp_path),
    )

    updated = await service.transition(document, DocumentStatus.QUEUED)
    assert updated.status == DocumentStatus.QUEUED.value
    assert updated.version == 2

    with pytest.raises(AppError) as caught:
        await service.transition(updated, DocumentStatus.APPROVED)
    assert caught.value.status_code == 409
    assert caught.value.code == "invalid_transition"

    await db_session.refresh(updated)
    assert updated.status == DocumentStatus.QUEUED.value
    assert updated.version == 2
