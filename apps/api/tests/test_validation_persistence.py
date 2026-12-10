"""Validation persistence and duplicate lookup tests."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import (
    Document,
    Invoice,
    InvoiceItem,
    Organization,
    User,
    ValidationResult,
)
from app.services.validation import ValidationService


def _settings(**overrides: object) -> Settings:
    return Settings(app_env="test", **overrides)  # type: ignore[arg-type]


async def _make_document(
    session: AsyncSession,
    *,
    organization: Organization | None = None,
    status: str = "review_required",
) -> tuple[Document, Organization]:
    if organization is None:
        organization = Organization(
            name="Validation Org",
            slug=f"validation-{uuid.uuid4().hex[:8]}",
        )
        session.add(organization)
        await session.flush()

    user = User(
        email=f"validation-{uuid.uuid4().hex[:8]}@example.com",
        password_hash="not-a-real-hash",
        display_name="Validation",
    )
    session.add(user)
    await session.flush()

    document = Document(
        organization_id=organization.id,
        uploaded_by=user.id,
        storage_key=uuid.uuid4().hex,
        filename="invoice.pdf",
        mime_type="application/pdf",
        size_bytes=100,
        checksum="c" * 64,
        page_count=1,
        status=status,
    )
    session.add(document)
    await session.flush()
    return document, organization


async def _make_invoice(
    session: AsyncSession,
    document: Document,
    organization: Organization,
    **overrides: object,
) -> Invoice:
    values: dict[str, object] = {
        "organization_id": organization.id,
        "document_id": document.id,
        "document_type": "invoice",
        "vendor_name": "Demo Supplies Ltd",
        "invoice_number": "DEMO-2026-001",
        "invoice_date": date(2026, 1, 15),
        "due_date": date(2026, 2, 14),
        "currency": "USD",
        "subtotal": Decimal("100.00"),
        "discount_total": None,
        "tax_total": Decimal("5.00"),
        "total": Decimal("105.00"),
        "payment_terms": "Net 30",
        "version": 1,
    }
    invoice = Invoice(**{**values, **overrides})  # type: ignore[arg-type]
    session.add(invoice)
    await session.flush()
    return invoice


async def _count_results(session: AsyncSession, document_id: uuid.UUID) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(ValidationResult)
            .where(ValidationResult.document_id == document_id)
        )
        or 0
    )


async def test_clean_invoice_stores_no_findings(db_session: AsyncSession) -> None:
    document, organization = await _make_document(db_session)
    invoice = await _make_invoice(db_session, document, organization)
    await db_session.commit()

    bundle = await ValidationService(db_session, _settings()).validate_document(document.id)

    assert bundle.invoice is not None
    assert bundle.invoice.id == invoice.id
    assert bundle.results == ()
    assert await _count_results(db_session, document.id) == 0


async def test_findings_are_persisted_with_details(db_session: AsyncSession) -> None:
    document, organization = await _make_document(db_session)
    await _make_invoice(db_session, document, organization, total=Decimal("106.00"))
    await db_session.commit()

    bundle = await ValidationService(db_session, _settings()).validate_document(document.id)

    assert len(bundle.results) == 1
    stored = bundle.results[0]
    assert stored.rule_code == "totals.arithmetic_mismatch"
    assert stored.severity == "error"
    assert stored.field_path == "total"
    assert stored.expected == "105.00"
    assert stored.actual == "106.00"
    assert stored.rule_version == "1.0"
    assert stored.details_json["difference"] == "1.00"
    assert stored.invoice_id is not None


async def test_line_items_are_included_in_validation(db_session: AsyncSession) -> None:
    document, organization = await _make_document(db_session)
    invoice = await _make_invoice(db_session, document, organization)
    db_session.add(
        InvoiceItem(
            invoice_id=invoice.id,
            position=1,
            description="Widget",
            quantity=Decimal("2"),
            unit_price=Decimal("50.00"),
            tax_rate=Decimal("5"),
            line_total=Decimal("120.00"),
        )
    )
    await db_session.commit()

    bundle = await ValidationService(db_session, _settings()).validate_document(document.id)

    codes = {result.rule_code for result in bundle.results}
    assert "line_item.arithmetic_mismatch" in codes


async def test_revalidation_replaces_previous_results(db_session: AsyncSession) -> None:
    document, organization = await _make_document(db_session)
    invoice = await _make_invoice(db_session, document, organization, total=Decimal("106.00"))
    await db_session.commit()
    service = ValidationService(db_session, _settings())

    first = await service.validate_document(document.id)
    assert len(first.results) == 1

    invoice.total = Decimal("105.00")
    await db_session.commit()

    second = await service.validate_document(document.id)

    assert second.results == ()
    assert await _count_results(db_session, document.id) == 0


async def test_reextraction_replaces_results(db_session: AsyncSession) -> None:
    document, organization = await _make_document(db_session)
    invoice = await _make_invoice(db_session, document, organization, total=Decimal("106.00"))
    await db_session.commit()
    service = ValidationService(db_session, _settings())

    await service.validate_document(document.id)
    assert await _count_results(db_session, document.id) == 1

    invoice.total = Decimal("105.00")
    invoice.version += 1
    await db_session.commit()
    await service.store_for_invoice(invoice)

    assert await _count_results(db_session, document.id) == 0


async def test_duplicate_candidates_are_organization_scoped(db_session: AsyncSession) -> None:
    other_document, organization = await _make_document(db_session)
    await _make_invoice(
        db_session,
        other_document,
        organization,
        invoice_number="DEMO-2026-001",
        total=Decimal("90.00"),
    )

    document, _ = await _make_document(db_session, organization=organization)
    await _make_invoice(db_session, document, organization)

    external_document, external_organization = await _make_document(db_session)
    await _make_invoice(
        db_session,
        external_document,
        external_organization,
        invoice_number="DEMO-2026-001",
    )
    await db_session.commit()

    bundle = await ValidationService(db_session, _settings()).validate_document(document.id)

    duplicates = [item for item in bundle.results if item.rule_code == "duplicate.candidate"]
    other_invoice_id = await db_session.scalar(
        select(Invoice.id).where(Invoice.document_id == other_document.id)
    )
    assert len(duplicates) == 1
    assert duplicates[0].details_json["candidate_id"] == str(other_invoice_id)


async def test_organization_tolerance_is_applied(db_session: AsyncSession) -> None:
    document, organization = await _make_document(db_session)
    organization.settings_json = {"validation_tolerance": "2.0"}
    await _make_invoice(db_session, document, organization, total=Decimal("106.00"))
    await db_session.commit()

    bundle = await ValidationService(db_session, _settings()).validate_document(document.id)

    assert not any(item.rule_code == "totals.arithmetic_mismatch" for item in bundle.results)


async def test_results_are_capped(db_session: AsyncSession) -> None:
    document, organization = await _make_document(db_session)
    invoice = await _make_invoice(db_session, document, organization)
    for position in range(1, 61):
        db_session.add(
            InvoiceItem(
                invoice_id=invoice.id,
                position=position,
                description=None,
                quantity=None,
                unit_price=None,
                tax_rate=None,
                line_total=None,
            )
        )
    await db_session.commit()

    bundle = await ValidationService(
        db_session,
        _settings(validation_max_results=50),
    ).validate_document(document.id)

    assert len(bundle.results) == 50
    assert await _count_results(db_session, document.id) == 50
    assert all(item.rule_code == "line_item.incomplete" for item in bundle.results)
