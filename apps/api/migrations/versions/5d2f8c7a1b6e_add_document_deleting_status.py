"""add document deleting status

Revision ID: 5d2f8c7a1b6e
Revises: 3a7c9e1b2d4f
Create Date: 2026-12-18 19:05:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5d2f8c7a1b6e"
down_revision: str | None = "3a7c9e1b2d4f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUSES = (
    "'uploaded', 'queued', 'processing', 'review_required', 'pending_approval', "
    "'approved', 'rejected', 'failed', 'automation_pending', 'automation_failed', "
    "'completed'"
)


def upgrade() -> None:
    op.drop_constraint(
        op.f("ck_documents_status_valid"),
        "documents",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_documents_status_valid"),
        "documents",
        f"status IN ({_STATUSES}, 'deleting')",
    )


def downgrade() -> None:
    op.execute("UPDATE documents SET status = 'failed' WHERE status = 'deleting'")
    op.drop_constraint(
        op.f("ck_documents_status_valid"),
        "documents",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_documents_status_valid"),
        "documents",
        f"status IN ({_STATUSES})",
    )
