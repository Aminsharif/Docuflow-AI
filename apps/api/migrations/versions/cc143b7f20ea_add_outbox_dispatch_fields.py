"""add outbox dispatch fields

Revision ID: cc143b7f20ea
Revises: 9e3ec75a6143
Create Date: 2026-12-10 20:46:23.273906

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "cc143b7f20ea"
down_revision: str | None = "9e3ec75a6143"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "outbox_events",
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "outbox_events",
        sa.Column("locked_by", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "outbox_events",
        sa.Column("last_error", sa.String(length=1000), nullable=True),
    )
    op.drop_constraint(
        op.f("ck_outbox_events_status_valid"),
        "outbox_events",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_outbox_events_status_valid"),
        "outbox_events",
        "status IN ('pending', 'dispatching', 'dispatched', 'failed')",
    )


def downgrade() -> None:
    op.execute("UPDATE outbox_events SET status = 'pending' WHERE status = 'dispatching'")
    op.drop_constraint(
        op.f("ck_outbox_events_status_valid"),
        "outbox_events",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_outbox_events_status_valid"),
        "outbox_events",
        "status IN ('pending', 'dispatched', 'failed')",
    )
    op.drop_column("outbox_events", "last_error")
    op.drop_column("outbox_events", "locked_by")
    op.drop_column("outbox_events", "locked_at")
