"""Document persistence queries."""

import uuid
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.documents import DocumentStatus
from app.models import Document, Invoice


class DocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, document_id: uuid.UUID) -> Document | None:
        return await self._session.get(Document, document_id)

    async def list_for_organization(
        self,
        organization_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
        status: DocumentStatus | None = None,
        search: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> tuple[list[tuple[Document, Invoice | None]], int]:
        conditions = [
            Document.organization_id == organization_id,
            Document.status != DocumentStatus.DELETING.value,
        ]
        if status is not None:
            conditions.append(Document.status == status.value)
        if search:
            pattern = f"%{search.strip()}%"
            conditions.append(
                or_(
                    Document.filename.ilike(pattern),
                    Invoice.vendor_name.ilike(pattern),
                    Invoice.invoice_number.ilike(pattern),
                )
            )
        if date_from is not None:
            conditions.append(
                Document.created_at >= datetime.combine(date_from, time.min, tzinfo=UTC)
            )
        if date_to is not None:
            conditions.append(
                Document.created_at
                < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=UTC)
            )

        statement = (
            select(Document, Invoice)
            .outerjoin(Invoice, Invoice.document_id == Document.id)
            .where(*conditions)
            .order_by(Document.created_at.desc(), Document.id.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self._session.execute(statement)).all()
        total = await self._session.scalar(
            select(func.count())
            .select_from(Document)
            .outerjoin(Invoice, Invoice.document_id == Document.id)
            .where(*conditions)
        )
        return [(row[0], row[1]) for row in rows], int(total or 0)
