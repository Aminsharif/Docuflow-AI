"""Integration configuration schemas."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class IntegrationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["n8n"] = "n8n"
    name: str = Field(min_length=1, max_length=100)
    webhook_url: HttpUrl
    signing_secret: str = Field(min_length=16, max_length=200)


class IntegrationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    webhook_url: HttpUrl | None = None
    signing_secret: str | None = Field(default=None, min_length=16, max_length=200)


class IntegrationResponse(BaseModel):
    id: UUID
    type: str
    name: str
    status: str
    webhook_url_masked: str
    signing_secret_masked: str
    signing_secret_set: bool
    last_tested_at: datetime | None
    last_test_error: str | None
    created_at: datetime
    updated_at: datetime


class IntegrationListResponse(BaseModel):
    items: list[IntegrationResponse]
