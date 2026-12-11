"""Organization and membership schemas."""

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

_SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
_CURRENCY_PATTERN = r"^[A-Z]{3}$"


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, min_length=1, max_length=80, pattern=_SLUG_PATTERN)
    default_currency: str = Field(default="USD", pattern=_CURRENCY_PATTERN)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Organization name must not be blank.")
        return stripped


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    default_currency: str | None = Field(default=None, pattern=_CURRENCY_PATTERN)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Organization name must not be blank.")
        return stripped

    @model_validator(mode="after")
    def _require_change(self) -> Self:
        if self.name is None and self.default_currency is None:
            raise ValueError("Provide at least one field to update.")
        return self


class OrganizationResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    default_currency: str
    role: str
    is_demo: bool = False
    created_at: datetime


class OrganizationListResponse(BaseModel):
    items: list[OrganizationResponse]
    total: int
    limit: int
    offset: int


class MemberResponse(BaseModel):
    user_id: UUID
    email: str
    display_name: str
    role: str
    status: str
    joined_at: datetime | None


class MemberRoleUpdate(BaseModel):
    role: str = Field(min_length=1, max_length=20)


class MemberListResponse(BaseModel):
    items: list[MemberResponse]
    total: int
    limit: int
    offset: int
