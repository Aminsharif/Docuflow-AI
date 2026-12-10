"""Invoice read/update service tests."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.models import Document, FieldChange, Invoice, InvoiceItem, Organization, User
from app.schemas.invoices import InvoiceItemUpdate, InvoiceUpdate
from app.services.invoices import InvoiceService
from app.services.validation import ValidationService


def _settings() -> Settings:
    return Settings(app_env="test")


async def _make_bundle(
    session: AsyncSession,
    *,
    status: str = "review_required",
    with_invoice: bool = True,
) -> tuple[User, Document, Invoice | None]:
    user = User(
        email=f"edit-{uuid.uuid4().hex[:8]}@example.com",
        password_hash="not-a-real-hash",
        display_name="Editor",
    )
    organization = Organization(
        name="Edit Org",
        slug=f"edit-{uuid.uuid4().hex[:8]}",
    )
    session.add_all([user, organization])
    await session.flush()

    document = Document(
        organization_id=organization.id,
        uploaded_by=user.id,
        storage_key=uuid.uuid4().hex,
        filename="invoice.pdf",
        mime_type="application/pdf",
        size_bytes=100,
        checksum="d" * 64,
        page_count=1,
        status=status,
    )
    session.add(document)
    await session.flush()

    if not with_invoice:
        await session.commit()
        return user, document, None

    invoice = Invoice(
        organization_id=organization.id,
        document_id=document.id,
        document_type="invoice",
        vendor_name="Demo Supplies Ltd",
        vendor_address="1 Example Street",
        vendor_tax_id="GB123",
        invoice_number="DEMO-2026-001",
        invoice_date=date(2026, 1, 15),
        due_date=date(2026, 2, 14),
        purchase_order_number="PO-7",
        currency="USD",
        subtotal=Decimal("120.00"),
        tax_total=Decimal("6.00"),
        total=Decimal("126.00"),
        payment_terms="Net 30",
        version=1,
    )
    session.add(invoice)
    await session.flush()
    session.add_all(
        [
            InvoiceItem(
                invoice_id=invoice.id,
                position=1,
                description="Widget",
                quantity=Decimal("2"),
                unit_price=Decimal("50.00"),
                tax_rate=Decimal("5"),
                line_total=Decimal("100.00"),
            ),
            InvoiceItem(
                invoice_id=invoice.id,
                position=2,
                description="Service",
                quantity=Decimal("1"),
                unit_price=Decimal("20.00"),
                tax_rate=Decimal("5"),
                line_total=Decimal("20.00"),
            ),
        ]
    )
    await session.commit()
    return user, document, invoice


async def _changes(session: AsyncSession, document_id: uuid.UUID) -> list[FieldChange]:
    return list(
        (
            await session.scalars(
                select(FieldChange)
                .where(FieldChange.document_id == document_id)
                .order_by(FieldChange.created_at, FieldChange.field_path)
            )
        ).all()
    )


async def test_get_returns_invoice_and_ordered_items(db_session: AsyncSession) -> None:
    _, document, _ = await _make_bundle(db_session)

    bundle = await InvoiceService(db_session, _settings()).get(document.id)

    assert bundle is not None
    assert bundle.invoice.version == 1
    assert [item.position for item in bundle.items] == [1, 2]
    assert [item.description for item in bundle.items] == ["Widget", "Service"]


async def test_get_returns_none_without_invoice(db_session: AsyncSession) -> None:
    _, document, _ = await _make_bundle(db_session, with_invoice=False)

    assert await InvoiceService(db_session, _settings()).get(document.id) is None


async def test_scalar_update_bumps_version_and_records_history(
    db_session: AsyncSession,
) -> None:
    user, document, _ = await _make_bundle(db_session)
    patch = InvoiceUpdate(
        version=1,
        total=Decimal("127.00"),
        reason="corrected the total",
    )

    bundle = await InvoiceService(db_session, _settings()).update(
        document.id,
        actor=user,
        patch=patch,
    )

    assert bundle.invoice.version == 2
    assert bundle.invoice.total == Decimal("127.0000")

    changes = await _changes(db_session, document.id)
    assert len(changes) == 1
    assert changes[0].field_path == "total"
    assert changes[0].old_value_json == "126.00"
    assert changes[0].new_value_json == "127.00"
    assert changes[0].actor_user_id == user.id
    assert changes[0].reason == "corrected the total"


async def test_update_revalidates_the_invoice(db_session: AsyncSession) -> None:
    user, document, _ = await _make_bundle(db_session)

    await InvoiceService(db_session, _settings()).update(
        document.id,
        actor=user,
        patch=InvoiceUpdate(version=1, total=Decimal("127.00")),
    )

    validation = await ValidationService(db_session, _settings()).load(document.id)
    assert any(result.rule_code == "totals.arithmetic_mismatch" for result in validation.results)


async def test_update_records_date_and_clears_nullable_fields(
    db_session: AsyncSession,
) -> None:
    user, document, _ = await _make_bundle(db_session)

    await InvoiceService(db_session, _settings()).update(
        document.id,
        actor=user,
        patch=InvoiceUpdate(
            version=1,
            invoice_date=date(2026, 1, 20),
            vendor_tax_id=None,
        ),
    )

    changes = {change.field_path: change for change in await _changes(db_session, document.id)}
    assert changes["invoice_date"].old_value_json == "2026-01-15"
    assert changes["invoice_date"].new_value_json == "2026-01-20"
    assert changes["vendor_tax_id"].old_value_json == "GB123"
    assert changes["vendor_tax_id"].new_value_json is None


async def test_line_item_replacement_renumbers_and_records_changes(
    db_session: AsyncSession,
) -> None:
    user, document, invoice = await _make_bundle(db_session)
    assert invoice is not None

    bundle = await InvoiceService(db_session, _settings()).update(
        document.id,
        actor=user,
        patch=InvoiceUpdate(
            version=1,
            line_items=[
                InvoiceItemUpdate(
                    description="Replacement widget",
                    quantity=Decimal("1"),
                    unit_price=Decimal("120.00"),
                    tax_rate=Decimal("5"),
                    line_total=Decimal("120.00"),
                )
            ],
        ),
    )

    assert bundle.invoice.version == 2
    assert len(bundle.items) == 1
    assert bundle.items[0].position == 1
    assert bundle.items[0].description == "Replacement widget"

    changes = await _changes(db_session, document.id)
    paths = {change.field_path for change in changes}
    assert "line_items[1].description" in paths
    assert "line_items[1].line_total" in paths
    removed = next(change for change in changes if change.field_path == "line_items[2]")
    assert removed.new_value_json is None
    assert removed.old_value_json is not None
    assert removed.old_value_json["description"] == "Service"


async def test_line_item_addition_is_recorded(db_session: AsyncSession) -> None:
    user, document, _ = await _make_bundle(db_session)

    await InvoiceService(db_session, _settings()).update(
        document.id,
        actor=user,
        patch=InvoiceUpdate(
            version=1,
            line_items=[
                InvoiceItemUpdate(
                    description="Widget",
                    quantity=Decimal("2"),
                    unit_price=Decimal("50.00"),
                    tax_rate=Decimal("5"),
                    line_total=Decimal("100.00"),
                ),
                InvoiceItemUpdate(
                    description="Service",
                    quantity=Decimal("1"),
                    unit_price=Decimal("20.00"),
                    tax_rate=Decimal("5"),
                    line_total=Decimal("20.00"),
                ),
                InvoiceItemUpdate(
                    description="Freight",
                    quantity=Decimal("1"),
                    unit_price=Decimal("5.00"),
                    tax_rate=Decimal("0"),
                    line_total=Decimal("5.00"),
                ),
            ],
        ),
    )

    changes = await _changes(db_session, document.id)
    added = next(change for change in changes if change.field_path == "line_items[3]")
    assert added.old_value_json is None
    assert added.new_value_json is not None
    assert added.new_value_json["description"] == "Freight"


async def test_noop_update_does_not_bump_version_or_record_history(
    db_session: AsyncSession,
) -> None:
    user, document, _ = await _make_bundle(db_session)

    bundle = await InvoiceService(db_session, _settings()).update(
        document.id,
        actor=user,
        patch=InvoiceUpdate(version=1, reason="looked at it"),
    )

    assert bundle.invoice.version == 1
    assert await _changes(db_session, document.id) == []


async def test_stale_version_is_rejected(db_session: AsyncSession) -> None:
    user, document, _ = await _make_bundle(db_session)

    with pytest.raises(AppError) as caught:
        await InvoiceService(db_session, _settings()).update(
            document.id,
            actor=user,
            patch=InvoiceUpdate(version=2, total=Decimal("127.00")),
        )

    assert caught.value.status_code == 409
    assert caught.value.code == "version_conflict"
    assert caught.value.details == {"current_version": 1, "provided_version": 2}
    refreshed = await InvoiceService(db_session, _settings()).get(document.id)
    assert refreshed is not None
    assert refreshed.invoice.version == 1
    assert refreshed.invoice.total == Decimal("126.0000")


async def test_edit_requires_review_state(db_session: AsyncSession) -> None:
    user, document, _ = await _make_bundle(db_session, status="pending_approval")

    with pytest.raises(AppError) as caught:
        await InvoiceService(db_session, _settings()).update(
            document.id,
            actor=user,
            patch=InvoiceUpdate(version=1, total=Decimal("127.00")),
        )

    assert caught.value.status_code == 409
    assert caught.value.code == "invalid_state"


async def test_update_without_invoice_conflicts(db_session: AsyncSession) -> None:
    user, document, _ = await _make_bundle(db_session, with_invoice=False)

    with pytest.raises(AppError) as caught:
        await InvoiceService(db_session, _settings()).update(
            document.id,
            actor=user,
            patch=InvoiceUpdate(version=1, total=Decimal("127.00")),
        )

    assert caught.value.status_code == 409
    assert caught.value.code == "invoice_not_found"
