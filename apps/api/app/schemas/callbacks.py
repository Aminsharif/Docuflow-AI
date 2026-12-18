"""Authenticated n8n callback schemas."""

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

CALLBACK_STATUSES = ("running", "succeeded", "failed", "timed_out")


class WorkflowCallback(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execution_id: UUID
    event_id: UUID
    integration_id: UUID
    attempt: int = Field(ge=1)
    status: Literal["running", "succeeded", "failed", "timed_out"]
    external_execution_id: str | None = Field(default=None, max_length=255)
    sandbox: bool | None = None
    simulated_action: str | None = Field(default=None, max_length=100)
    summary: dict[str, Any] | None = None


class WorkflowCallbackResponse(BaseModel):
    ok: bool = True
    execution_id: UUID
    status: str
