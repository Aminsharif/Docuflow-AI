"""Document lifecycle states and legal transitions."""

from enum import StrEnum


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"
    QUEUED = "queued"
    PROCESSING = "processing"
    REVIEW_REQUIRED = "review_required"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"
    AUTOMATION_PENDING = "automation_pending"
    AUTOMATION_FAILED = "automation_failed"
    COMPLETED = "completed"
    DELETING = "deleting"


DOCUMENT_STATUSES = tuple(status.value for status in DocumentStatus)


class InvalidDocumentTransition(ValueError):
    """Raised when a requested document state change is not legal."""


# `failed -> queued` is an authorized-retry extension beyond the master plan's
# diagram; every other edge mirrors the plan.
ALLOWED_TRANSITIONS: dict[DocumentStatus, frozenset[DocumentStatus]] = {
    DocumentStatus.UPLOADED: frozenset({DocumentStatus.QUEUED}),
    DocumentStatus.QUEUED: frozenset({DocumentStatus.PROCESSING, DocumentStatus.FAILED}),
    DocumentStatus.PROCESSING: frozenset(
        {
            DocumentStatus.REVIEW_REQUIRED,
            DocumentStatus.PENDING_APPROVAL,
            DocumentStatus.FAILED,
        }
    ),
    DocumentStatus.REVIEW_REQUIRED: frozenset(
        {
            DocumentStatus.PROCESSING,
            DocumentStatus.PENDING_APPROVAL,
            DocumentStatus.REJECTED,
        }
    ),
    DocumentStatus.PENDING_APPROVAL: frozenset({DocumentStatus.APPROVED, DocumentStatus.REJECTED}),
    DocumentStatus.APPROVED: frozenset(
        {DocumentStatus.AUTOMATION_PENDING, DocumentStatus.COMPLETED}
    ),
    DocumentStatus.REJECTED: frozenset(),
    DocumentStatus.FAILED: frozenset({DocumentStatus.QUEUED}),
    DocumentStatus.AUTOMATION_PENDING: frozenset(
        {DocumentStatus.COMPLETED, DocumentStatus.AUTOMATION_FAILED}
    ),
    DocumentStatus.AUTOMATION_FAILED: frozenset({DocumentStatus.AUTOMATION_PENDING}),
    DocumentStatus.COMPLETED: frozenset(),
    DocumentStatus.DELETING: frozenset(),
}


def allowed_next_states(status: str | DocumentStatus) -> frozenset[DocumentStatus]:
    try:
        current = DocumentStatus(status)
    except ValueError:
        return frozenset()
    return ALLOWED_TRANSITIONS[current]


def ensure_transition(
    current: str | DocumentStatus,
    target: str | DocumentStatus,
) -> DocumentStatus:
    current_status = DocumentStatus(current)
    target_status = DocumentStatus(target)
    if target_status not in ALLOWED_TRANSITIONS[current_status]:
        raise InvalidDocumentTransition(
            f"Cannot move document from {current_status.value} to {target_status.value}."
        )
    return target_status
