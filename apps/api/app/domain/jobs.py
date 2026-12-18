"""Durable job lifecycle constants."""

from enum import StrEnum


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


JOB_STATUSES = tuple(status.value for status in JobStatus)

EXTRACT_INVOICE_JOB = "extract_invoice"
DELETE_DOCUMENT_JOB = "delete_document"


def extraction_dedupe_key(document_id: object) -> str:
    """Return the single-flight key for an extraction job."""
    return f"{EXTRACT_INVOICE_JOB}:{document_id}"
