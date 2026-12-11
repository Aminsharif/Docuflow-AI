"""Extraction run read schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ExtractionRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: str
    provider: str
    model: str
    schema_version: str
    page_count: int
    error_code: str | None
    error_message: str | None
    started_at: datetime
    completed_at: datetime | None


class ExtractionRunListResponse(BaseModel):
    items: list[ExtractionRunResponse]
    total: int = 0
    limit: int = 20
    offset: int = 0
