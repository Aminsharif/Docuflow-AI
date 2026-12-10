"""Audit log read schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class AuditLogItem(BaseModel):
    id: UUID
    actor_type: str
    actor_id: UUID | None
    actor_name: str | None
    actor_email: str | None
    action: str
    resource_type: str
    resource_id: UUID | None
    metadata: dict[str, Any]
    request_id: str | None
    created_at: datetime


class AuditLogListResponse(BaseModel):
    items: list[AuditLogItem]
    total: int
    limit: int
    offset: int
