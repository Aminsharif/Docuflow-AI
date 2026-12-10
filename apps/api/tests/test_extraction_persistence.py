"""Extraction run and invoice persistence tests."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.extraction.schemas import InvoiceExtractionV1
from app.models import Document, ExtractionRun, Invoice, InvoiceItem, Organization, User
from app.services.extraction_persistence import ExtractionPersistenceService


def _extraction(**overrides: object) -> InvoiceExtractionV1:
    payload: dict[str, object] = {
        "document_type": "invoice",
        "vendor": {
            "name": "Example Supplies Ltd",
            "address": "1 Example Street",
            "tax_id": "GB123",
        },
        "invoice_number": "DEMO-1001",
        "invoice_date": "2026-01-15",
        "due_date": "2026-02-14",
        "purchase_order_number": "PO-7",
        "currency": "usd",
        "subtotal": "100.0000",
        "discount_total": None,
        "tax_total": "5.00",
        "total": "105.00",
        "payment_terms": "Net 30",
        "line_items": [
            {
                "description": "Widget",
                "quantity": "2",
                "unit_price": "50.00",
                "tax_rate": "5",
                "line_total": "100.00",
            }
        ],
        "extraction_metadata": {
            "provider": "openai",
            "model": "test-model",
            "schema_version": "1.0",
            "processed_at": datetime(2026, 12, 10, tzinfo=UTC).isoformat(),
            "page_count": 2,
        },
    }
    return InvoiceExtractionV1.model_validate({**payload, **overrides})


async def _make_document(db_session: AsyncSession) -> tuple[Document, Organization]:
    user = User(
        email=f"persist-{uuid.uuid4().hex[:8]}@example.com",
        password_hash="not-a-real-hash",
        display_name="Persist",
    )
    organization = Organization(
        name="Persist Org",
        slug=f"persist-{uuid.uuid4().hex[:8]}",
    )
    db_session.add_all([user, organization])
    await db_session.flush()

    document = Document(
        organization_id=organization.id,
        uploaded_by=user.id,
        storage_key=uuid.uuid4().hex,
        filename="invoice.pdf",
        mime_type="application/pdf",
        size_bytes=100,
        checksum="a" * 64,
        page_count=2,
        status="uploaded",
    )
    db_session.add(document)
    await db_session.commit()
    return document, organization


async def test_complete_run_normalizes_invoice_and_items(
    db_session: AsyncSession,
) -> None:
    document, organization = await _make_document(db_session)
    service = ExtractionPersistenceService(db_session)

    run = await service.start_run(
        document.id,
        provider="openai",
        model="test-model",
        schema_version="1.0",
        page_count=2,
    )
    assert run.status == "running"
    assert run.raw_result_reference is None

    invoice = await service.complete_run(run, _extraction())

    assert run.status == "succeeded"
    assert run.completed_at is not None
    assert invoice.organization_id == organization.id
    assert invoice.document_id == document.id
    assert invoice.extraction_run_id == run.id
    assert invoice.document_type == "invoice"
    assert invoice.vendor_name == "Example Supplies Ltd"
    assert invoice.currency == "USD"
    assert invoice.invoice_date == date(2026, 1, 15)
    assert invoice.subtotal == Decimal("100.0000")
    assert invoice.tax_total == Decimal("5.00")
    assert invoice.total == Decimal("105.00")
    assert invoice.version == 1

    items = list(
        (
            await db_session.scalars(
                select(InvoiceItem)
                .where(InvoiceItem.invoice_id == invoice.id)
                .order_by(InvoiceItem.position)
            )
        ).all()
    )
    assert len(items) == 1
    assert items[0].position == 1
    assert items[0].description == "Widget"
    assert items[0].quantity == Decimal("2")
    assert items[0].line_total == Decimal("100.00")


async def test_reprocessing_updates_invoice_and_replaces_items(
    db_session: AsyncSession,
) -> None:
    document, _ = await _make_document(db_session)
    service = ExtractionPersistenceService(db_session)

    first_run = await service.start_run(
        document.id,
        provider="openai",
        model="test-model",
        schema_version="1.0",
        page_count=2,
    )
    first = await service.complete_run(first_run, _extraction())

    second_run = await service.start_run(
        document.id,
        provider="openai",
        model="test-model",
        schema_version="1.0",
        page_count=2,
    )
    updated = await service.complete_run(
        second_run,
        _extraction(
            total="200.00",
            line_items=[
                {
                    "description": "Replacement item",
                    "quantity": "1",
                    "unit_price": "200.00",
                    "tax_rate": None,
                    "line_total": "200.00",
                }
            ],
        ),
    )

    assert updated.id == first.id
    assert updated.version == 2
    assert updated.total == Decimal("200.00")

    count = await db_session.scalar(
        select(func.count()).select_from(InvoiceItem).where(InvoiceItem.invoice_id == first.id)
    )
    assert count == 1
    items = list(
        (
            await db_session.scalars(select(InvoiceItem).where(InvoiceItem.invoice_id == first.id))
        ).all()
    )
    assert items[0].description == "Replacement item"

    runs = list(
        (
            await db_session.scalars(
                select(ExtractionRun).where(ExtractionRun.document_id == document.id)
            )
        ).all()
    )
    assert len(runs) == 2
    assert all(run.status == "succeeded" for run in runs)


async def test_failure_is_recorded_without_invoice(
    db_session: AsyncSession,
) -> None:
    document, _ = await _make_document(db_session)
    service = ExtractionPersistenceService(db_session)
    run = await service.start_run(
        document.id,
        provider="openai",
        model="test-model",
        schema_version="1.0",
        page_count=2,
    )

    await service.fail_run(run, code="provider_timeout", message="timed out\nretry later")

    assert run.status == "failed"
    assert run.error_code == "provider_timeout"
    assert run.error_message == "timed out retry later"
    assert run.completed_at is not None
    assert await service.get_invoice(document.id) is None


async def test_document_delete_cascades_runs_and_invoice(
    db_session: AsyncSession,
) -> None:
    document, _ = await _make_document(db_session)
    service = ExtractionPersistenceService(db_session)
    run = await service.start_run(
        document.id,
        provider="openai",
        model="test-model",
        schema_version="1.0",
        page_count=2,
    )
    invoice = await service.complete_run(run, _extraction())

    await db_session.delete(document)
    await db_session.flush()

    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(ExtractionRun)
            .where(ExtractionRun.document_id == document.id)
        )
        == 0
    )
    assert (
        await db_session.scalar(
            select(func.count()).select_from(Invoice).where(Invoice.id == invoice.id)
        )
        == 0
    )
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(InvoiceItem)
            .where(InvoiceItem.invoice_id == invoice.id)
        )
        == 0
    )
