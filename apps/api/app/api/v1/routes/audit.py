"""Audit timeline route."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import DbSession, OrgAuditRead
from app.models import AuditLog, User
from app.schemas.audit import AuditLogItem, AuditLogListResponse

router = APIRouter(tags=["audit"])


@router.get(
    "/organizations/{organization_id}/audit-logs",
    response_model=AuditLogListResponse,
    summary="List the organization audit timeline",
)
async def list_audit_logs(
    context: OrgAuditRead,
    session: DbSession,
    action: Annotated[str | None, Query(max_length=100)] = None,
    resource_type: Annotated[str | None, Query(max_length=50)] = None,
    resource_id: Annotated[uuid.UUID | None, Query()] = None,
    actor_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditLogListResponse:
    conditions = [AuditLog.organization_id == context.organization.id]
    if action:
        conditions.append(AuditLog.action == action)
    if resource_type:
        conditions.append(AuditLog.resource_type == resource_type)
    if resource_id:
        conditions.append(AuditLog.resource_id == resource_id)
    if actor_id:
        conditions.append(AuditLog.actor_id == actor_id)

    total = int(
        await session.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    )
    rows = (
        await session.execute(
            select(AuditLog, User.display_name, User.email)
            .outerjoin(User, User.id == AuditLog.actor_id)
            .where(*conditions)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()

    items = [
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
        for entry, display_name, email in rows
    ]
    return AuditLogListResponse(items=items, total=total, limit=limit, offset=offset)
