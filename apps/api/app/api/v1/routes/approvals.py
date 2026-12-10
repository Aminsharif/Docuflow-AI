"""Approvals queue route."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select

from app.api.deps import DbSession, OrgDecide
from app.models import Document, Invoice
from app.schemas.approvals import ApprovalQueueItem, ApprovalQueueResponse

router = APIRouter(tags=["approvals"])


def _like(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@router.get(
    "/organizations/{organization_id}/approvals",
    response_model=ApprovalQueueResponse,
    summary="List documents for the approvals queue",
)
async def list_approvals(
    context: OrgDecide,
    session: DbSession,
    status: Annotated[
        Literal["all", "pending_approval", "approved", "rejected"],
        Query(),
    ] = "pending_approval",
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ApprovalQueueResponse:
    conditions = [Document.organization_id == context.organization.id]
    if status == "all":
        conditions.append(Document.status.in_(("pending_approval", "approved", "rejected")))
    else:
        conditions.append(Document.status == status)
    if q and q.strip():
        pattern = _like(q.strip())
        conditions.append(
            or_(
                Document.filename.ilike(pattern, escape="\\"),
                Invoice.vendor_name.ilike(pattern, escape="\\"),
                Invoice.invoice_number.ilike(pattern, escape="\\"),
            )
        )

    total = int(
        await session.scalar(
            select(func.count())
            .select_from(Document)
            .join(Invoice, Invoice.document_id == Document.id)
            .where(*conditions)
        )
        or 0
    )

    order = (
        Document.updated_at.asc() if status == "pending_approval" else Document.updated_at.desc()
    )
    rows = (
        await session.execute(
            select(Document, Invoice)
            .join(Invoice, Invoice.document_id == Document.id)
            .where(*conditions)
            .order_by(order, Document.id.asc())
            .limit(limit)
            .offset(offset)
        )
    ).all()

    items = [
        ApprovalQueueItem(
            document_id=document.id,
            filename=document.filename,
            status=document.status,
            document_version=document.version,
            vendor_name=invoice.vendor_name,
            invoice_number=invoice.invoice_number,
            currency=invoice.currency,
            total=invoice.total,
            invoice_version=invoice.version,
            submitted_at=document.updated_at,
            created_at=document.created_at,
        )
        for document, invoice in rows
    ]
    return ApprovalQueueResponse(items=items, total=total, limit=limit, offset=offset)
