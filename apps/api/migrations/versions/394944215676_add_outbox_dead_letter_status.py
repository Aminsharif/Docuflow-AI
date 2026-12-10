"""add outbox dead letter status

Revision ID: 394944215676
Revises: cc143b7f20ea
Create Date: 2026-12-10 20:54:07.129972

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "394944215676"
down_revision: str | None = "cc143b7f20ea"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        op.f("ck_outbox_events_status_valid"),
        "outbox_events",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_outbox_events_status_valid"),
        "outbox_events",
        "status IN ('pending', 'dispatching', 'dispatched', 'failed', 'dead_letter')",
    )


def downgrade() -> None:
    op.execute("UPDATE outbox_events SET status = 'failed' WHERE status = 'dead_letter'")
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
