"""Dashboard summary service."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.documents import DocumentStatus
from app.models import AuditLog, Document, User


class DashboardService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def summary(
        self,
        organization_id: uuid.UUID,
        *,
        window_days: int,
        activity_limit: int = 5,
    ) -> tuple[dict[str, int], datetime, list[tuple[AuditLog, str | None, str | None]]]:
        since = datetime.now(UTC) - timedelta(days=window_days)
        status_rows = (
            await self._session.execute(
                select(Document.status, func.count())
                .where(
                    Document.organization_id == organization_id,
                    Document.created_at >= since,
                    Document.status != DocumentStatus.DELETING.value,
                )
                .group_by(Document.status)
            )
        ).all()
        counts = {
            status.value: 0 for status in DocumentStatus if status is not DocumentStatus.DELETING
        }
        for status, count in status_rows:
            counts[str(status)] = int(count)

        activity_rows = (
            await self._session.execute(
                select(AuditLog, User.display_name, User.email)
                .outerjoin(User, User.id == AuditLog.actor_id)
                .where(
                    AuditLog.organization_id == organization_id,
                    AuditLog.created_at >= since,
                )
                .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                .limit(activity_limit)
            )
        ).all()
        return counts, since, [(row[0], row[1], row[2]) for row in activity_rows]
