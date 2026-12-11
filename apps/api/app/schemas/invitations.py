"""Invitation API schemas."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

InvitationRole = Literal["admin", "reviewer", "approver", "viewer"]


class InvitationCreate(BaseModel):
    email: EmailStr
    role: InvitationRole = "reviewer"


class InvitationResponse(BaseModel):
    id: UUID
    email: str
    role: str
    status: str
    expires_at: datetime
    accepted_at: datetime | None
    created_at: datetime


class InvitationListResponse(BaseModel):
    items: list[InvitationResponse]


class AcceptInvitationRequest(BaseModel):
    token: str = Field(min_length=10, max_length=500)


class InvitationAcceptResponse(BaseModel):
    organization_id: UUID
    organization_name: str
    role: str
