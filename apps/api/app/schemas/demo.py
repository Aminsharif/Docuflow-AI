"""Public demo session schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class DemoQuotaInfo(BaseModel):
    limits: dict[str, int]
    usage: dict[str, int]


class DemoSessionResponse(BaseModel):
    id: UUID
    organization_id: UUID
    user_id: UUID
    expires_at: datetime
    remaining_seconds: int = Field(ge=0)
    quotas: DemoQuotaInfo
    sandbox_notice: str


SANDBOX_NOTICE = (
    "Sandbox demo. Prepared fictional invoices only. "
    "No real emails, payments, webhooks or uploads are performed."
)
