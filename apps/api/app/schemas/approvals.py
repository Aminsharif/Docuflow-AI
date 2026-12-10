"""Approvals queue schemas."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, field_serializer

from app.validation import format_decimal


class ApprovalQueueItem(BaseModel):
    document_id: UUID
    filename: str
    status: str
    document_version: int
    vendor_name: str | None
    invoice_number: str | None
    currency: str | None
    total: Decimal | None
    invoice_version: int
    submitted_at: datetime
    created_at: datetime

    @field_serializer("total")
    def _serialize_total(self, value: Decimal | None) -> str | None:
        return format_decimal(value) if value is not None else None


class ApprovalQueueResponse(BaseModel):
    items: list[ApprovalQueueItem]
    total: int
    limit: int
    offset: int
