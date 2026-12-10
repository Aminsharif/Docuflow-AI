"""Document review transition schemas."""

from pydantic import BaseModel, ConfigDict, Field


class DocumentTransitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)


class DecisionRequest(DocumentTransitionRequest):
    comment: str | None = Field(default=None, max_length=2000)
