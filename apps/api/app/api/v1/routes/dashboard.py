"""Organization dashboard summary route."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DbSession, OrgRead
from app.schemas.audit import AuditLogItem
from app.schemas.dashboard import DashboardCounts, DashboardResponse
from app.services.dashboard import DashboardService

router = APIRouter(tags=["dashboard"])


@router.get(
    "/organizations/{organization_id}/dashboard",
    response_model=DashboardResponse,
    summary="Organization dashboard summary",
)
async def get_dashboard(
    context: OrgRead,
    session: DbSession,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> DashboardResponse:
    counts, since, activity_rows = await DashboardService(session).summary(
        context.organization.id,
        window_days=days,
    )
    return DashboardResponse(
        window_days=days,
        since=since,
        counts=DashboardCounts(
            total_documents=sum(counts.values()),
            uploaded=counts.get("uploaded", 0),
            queued=counts.get("queued", 0),
            processing=counts.get("processing", 0),
            review_required=counts.get("review_required", 0),
            pending_approval=counts.get("pending_approval", 0),
            approved=counts.get("approved", 0),
            rejected=counts.get("rejected", 0),
            failed=counts.get("failed", 0),
            automation_pending=counts.get("automation_pending", 0),
            automation_failed=counts.get("automation_failed", 0),
            completed=counts.get("completed", 0),
        ),
        recent_activity=[
            AuditLogItem(
                id=entry.id,
                actor_type=entry.actor_type,
                actor_id=entry.actor_id,
                actor_name=display_name,
                actor_email=email,
                action=entry.action,
                resource_type=entry.resource_type,
                resource_id=entry.resource_id,
                metadata=entry.metadata_json,
                request_id=entry.request_id,
                created_at=entry.created_at,
            )
            for entry, display_name, email in activity_rows
        ],
    )
