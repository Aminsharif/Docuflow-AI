"""Document API schemas."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_serializer


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    filename: str
    mime_type: str
    size_bytes: int
    checksum: str
    page_count: int
    status: str
    version: int
    created_at: datetime
    vendor_name: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    currency: str | None = None
    total: Decimal | None = None

    @field_serializer("total")
    def _serialize_total(self, value: Decimal | None) -> str | None:
        return format(value, "f") if value is not None else None


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    limit: int
    offset: int


class DownloadUrlResponse(BaseModel):
    url: str
    mode: Literal["presigned", "authenticated"]
    expires_in_seconds: int | None
