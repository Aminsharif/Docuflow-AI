"""Organization integrations with encrypted configuration."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin
from app.domain.integrations import INTEGRATION_STATUSES, INTEGRATION_TYPES

_TYPE_SQL = ", ".join(f"'{value}'" for value in INTEGRATION_TYPES)
_STATUS_SQL = ", ".join(f"'{value}'" for value in INTEGRATION_STATUSES)


class Integration(TimestampMixin, Base):
    __tablename__ = "integrations"
    __table_args__ = (
        CheckConstraint(f"type IN ({_TYPE_SQL})", name="type_valid"),
        CheckConstraint(f"status IN ({_STATUS_SQL})", name="status_valid"),
        UniqueConstraint("organization_id", "name", name="organization_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    encrypted_config_reference: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="unverified",
    )
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_test_error: Mapped[str | None] = mapped_column(String(500))
