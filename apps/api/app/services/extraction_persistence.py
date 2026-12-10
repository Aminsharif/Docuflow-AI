"""Persist extraction runs and normalize invoice data."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.extractions import ExtractionRunStatus
from app.extraction.schemas import InvoiceExtractionV1
from app.models import Document, ExtractionRun, Invoice, InvoiceItem


class ExtractionPersistenceService:
    """Writes runs and one normalized invoice per document.

    Raw provider output is intentionally not persisted. `raw_result_reference` is reserved for
    a future opt-in object-storage reference governed by the retention policy.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def start_run(
        self,
        document_id: uuid.UUID,
        *,
        provider: str,
        model: str,
        schema_version: str,
        page_count: int,
    ) -> ExtractionRun:
        run = ExtractionRun(
            document_id=document_id,
            provider=provider,
            model=model,
            schema_version=schema_version,
            status=ExtractionRunStatus.RUNNING.value,
            page_count=page_count,
            started_at=datetime.now(UTC),
        )
        self._db.add(run)
        await self._db.commit()
        await self._db.refresh(run)
        return run

    async def complete_run(
        self,
        run: ExtractionRun,
        extraction: InvoiceExtractionV1,
    ) -> Invoice:
        document = await self._db.get(Document, run.document_id)
        if document is None:
            raise ValueError("Document no longer exists.")

        invoice = await self._db.scalar(
            select(Invoice).where(Invoice.document_id == run.document_id)
        )
        if invoice is None:
            invoice = Invoice(
                organization_id=document.organization_id,
                document_id=run.document_id,
                version=1,
            )
            self._db.add(invoice)
            await self._db.flush()
        else:
            invoice.version += 1

        invoice.extraction_run_id = run.id
        invoice.document_type = extraction.document_type.value
        invoice.vendor_name = extraction.vendor.name
        invoice.vendor_address = extraction.vendor.address
        invoice.vendor_tax_id = extraction.vendor.tax_id
        invoice.invoice_number = extraction.invoice_number
        invoice.invoice_date = extraction.invoice_date
        invoice.due_date = extraction.due_date
        invoice.purchase_order_number = extraction.purchase_order_number
        invoice.currency = extraction.currency
        invoice.subtotal = extraction.subtotal
        invoice.discount_total = extraction.discount_total
        invoice.tax_total = extraction.tax_total
        invoice.total = extraction.total
        invoice.payment_terms = extraction.payment_terms

        await self._db.execute(delete(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id))
        for position, item in enumerate(extraction.line_items, start=1):
            self._db.add(
                InvoiceItem(
                    invoice_id=invoice.id,
                    position=position,
                    description=item.description,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    tax_rate=item.tax_rate,
                    line_total=item.line_total,
                )
            )

        run.status = ExtractionRunStatus.SUCCEEDED.value
        run.completed_at = datetime.now(UTC)
        run.page_count = extraction.extraction_metadata.page_count
        run.error_code = None
        run.error_message = None

        try:
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise

        await self._db.refresh(invoice)
        return invoice

    async def fail_run(
        self,
        run: ExtractionRun,
        *,
        code: str,
        message: str,
    ) -> None:
        run.status = ExtractionRunStatus.FAILED.value
        run.error_code = code[:100]
        run.error_message = message.replace("\n", " ").strip()[:1000]
        run.completed_at = datetime.now(UTC)
        await self._db.commit()

    async def get_invoice(self, document_id: uuid.UUID) -> Invoice | None:
        return await self._db.scalar(select(Invoice).where(Invoice.document_id == document_id))
