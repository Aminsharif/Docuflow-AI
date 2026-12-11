"""Dashboard summary schemas."""

from datetime import datetime

from pydantic import BaseModel

from app.schemas.audit import AuditLogItem


class DashboardCounts(BaseModel):
    total_documents: int = 0
    uploaded: int = 0
    queued: int = 0
    processing: int = 0
    review_required: int = 0
    pending_approval: int = 0
    approved: int = 0
    rejected: int = 0
    failed: int = 0
    automation_pending: int = 0
    automation_failed: int = 0
    completed: int = 0


class DashboardResponse(BaseModel):
    window_days: int
    since: datetime
    counts: DashboardCounts
    recent_activity: list[AuditLogItem]
