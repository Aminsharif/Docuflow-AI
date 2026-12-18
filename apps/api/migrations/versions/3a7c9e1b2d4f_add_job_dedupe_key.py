"""add job dedupe key

Revision ID: 3a7c9e1b2d4f
Revises: 844a2f7590a4
Create Date: 2026-12-18 19:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3a7c9e1b2d4f"
down_revision: str | None = "844a2f7590a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("dedupe_key", sa.String(length=255), nullable=True))
    op.execute(
        """
        UPDATE jobs
        SET dedupe_key = 'extract_invoice:' || (payload_json->>'document_id')
        WHERE type = 'extract_invoice'
          AND status IN ('pending', 'running')
          AND payload_json ? 'document_id'
          AND payload_json->>'document_id' <> ''
          AND dedupe_key IS NULL
        """
    )
    op.execute(
        """
        WITH ranked AS (
            SELECT id,
                   row_number() OVER (
                       PARTITION BY dedupe_key
                       ORDER BY CASE WHEN status = 'running' THEN 0 ELSE 1 END,
                                created_at,
                                id
                   ) AS rank
            FROM jobs
            WHERE dedupe_key IS NOT NULL
              AND status IN ('pending', 'running')
        )
        UPDATE jobs
        SET status = 'failed',
            locked_at = NULL,
            locked_by = NULL,
            last_error = 'duplicate_active_job',
            updated_at = now()
        WHERE id IN (SELECT id FROM ranked WHERE rank > 1)
        """
    )
    op.create_index(
        "uq_jobs_active_dedupe_key",
        "jobs",
        ["dedupe_key"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending', 'running')"),
    )


def downgrade() -> None:
    op.drop_index("uq_jobs_active_dedupe_key", table_name="jobs")
    op.drop_column("jobs", "dedupe_key")
