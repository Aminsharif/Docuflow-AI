"""Extraction run lifecycle constants."""

from enum import StrEnum


class ExtractionRunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


EXTRACTION_RUN_STATUSES = tuple(status.value for status in ExtractionRunStatus)
