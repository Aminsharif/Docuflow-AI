"""Document API schemas."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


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


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    limit: int
    offset: int


class DownloadUrlResponse(BaseModel):
    url: str
    mode: Literal["presigned", "authenticated"]
    expires_in_seconds: int | None
