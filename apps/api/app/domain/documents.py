"""Document lifecycle constants."""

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


DOCUMENT_STATUSES = tuple(status.value for status in DocumentStatus)
