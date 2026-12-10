"""Durable job lifecycle constants."""

from enum import StrEnum


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


JOB_STATUSES = tuple(status.value for status in JobStatus)

EXTRACT_INVOICE_JOB = "extract_invoice"
