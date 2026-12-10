"""Workflow execution history schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class WorkflowExecutionResponse(BaseModel):
    id: UUID
    organization_id: UUID
    outbox_event_id: UUID
    event_type: str
    document_id: UUID
    integration_id: UUID | None
    integration_name: str | None
    external_execution_id: str | None
    status: str
    attempt: int
    response_summary: dict[str, Any] | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime


class WorkflowExecutionListResponse(BaseModel):
    items: list[WorkflowExecutionResponse]
    total: int
    limit: int
    offset: int
