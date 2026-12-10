"""Document API schemas."""

from datetime import datetime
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
