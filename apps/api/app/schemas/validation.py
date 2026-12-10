"""Validation API schemas."""

from typing import Any
from uuid import UUID

from pydantic import BaseModel


class ValidationFindingResponse(BaseModel):
    rule_code: str
    severity: str
    message: str
    field_path: str | None
    expected: str | None
    actual: str | None
    rule_version: str
    details: dict[str, Any]


class ValidationResponse(BaseModel):
    document_id: UUID
    invoice_id: UUID
    invoice_version: int
    findings: list[ValidationFindingResponse]
    error_count: int
    warning_count: int
    info_count: int
    has_errors: bool
