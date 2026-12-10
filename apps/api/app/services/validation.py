"""Persist deterministic validation runs and load duplicate candidates."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import case, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.models import Invoice, InvoiceItem, Organization, ValidationResult
from app.validation import (
    DuplicateCandidate,
    InvoiceLineSnapshot,
    InvoiceSnapshot,
    ValidationContext,
    ValidationFinding,
    validate_invoice,
)

DEFAULT_TOLERANCE = Decimal("0.01")
MAX_DUPLICATE_CANDIDATES = 200


@dataclass(frozen=True)
class ValidationBundle:
    """Current invoice plus its stored findings."""

    invoice: Invoice | None
    results: tuple[ValidationResult, ...]


class ValidationService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._db = session
        self._settings = settings

    async def get_invoice(self, document_id: uuid.UUID) -> Invoice | None:
        return await self._db.scalar(select(Invoice).where(Invoice.document_id == document_id))

    async def load(self, document_id: uuid.UUID) -> ValidationBundle:
        invoice = await self.get_invoice(document_id)
        if invoice is None:
            return ValidationBundle(invoice=None, results=())

        severity_order = case(
            (ValidationResult.severity == "error", 0),
            (ValidationResult.severity == "warning", 1),
            else_=2,
        )
        statement = (
            select(ValidationResult)
            .where(ValidationResult.document_id == document_id)
            .order_by(
                severity_order,
                ValidationResult.created_at,
                ValidationResult.field_path,
                ValidationResult.rule_code,
            )
            .limit(self._settings.validation_max_results)
        )
        results = tuple((await self._db.scalars(statement)).all())
        return ValidationBundle(invoice=invoice, results=results)

    async def validate_document(self, document_id: uuid.UUID) -> ValidationBundle:
        invoice = await self.get_invoice(document_id)
        if invoice is None:
            raise AppError(
                "invoice_not_found",
                "No extracted invoice is available for validation.",
                status_code=409,
            )

        await self.store_for_invoice(invoice)
        return await self.load(document_id)

    async def ensure_for_invoice(self, invoice: Invoice) -> None:
        if not await self.has_results(invoice.document_id):
            await self.store_for_invoice(invoice)

    async def has_results(self, document_id: uuid.UUID) -> bool:
        result = await self._db.scalar(
            select(ValidationResult.id).where(ValidationResult.document_id == document_id).limit(1)
        )
        return result is not None

    async def store_for_invoice(
        self,
        invoice: Invoice,
        *,
        commit: bool = True,
    ) -> tuple[ValidationFinding, ...]:
        organization = await self._db.get(Organization, invoice.organization_id)
        items = tuple(
            (
                await self._db.scalars(
                    select(InvoiceItem)
                    .where(InvoiceItem.invoice_id == invoice.id)
                    .order_by(InvoiceItem.position)
                )
            ).all()
        )
        context = ValidationContext(
            organization_default_currency=(
                organization.default_currency if organization is not None else None
            ),
            tolerance=_policy_tolerance(organization.settings_json if organization else {}),
            today=datetime.now(UTC).date(),
            duplicate_candidates=await self._duplicate_candidates(invoice),
        )
        report = validate_invoice(_snapshot(invoice, items), context)
        findings = report.findings[: self._settings.validation_max_results]

        await self._db.execute(
            delete(ValidationResult).where(ValidationResult.document_id == invoice.document_id)
        )
        for finding in findings:
            self._db.add(
                ValidationResult(
                    document_id=invoice.document_id,
                    invoice_id=invoice.id,
                    rule_code=finding.rule_code,
                    severity=finding.severity.value,
                    message=finding.message[:1000],
                    field_path=finding.field_path,
                    expected=finding.expected,
                    actual=finding.actual,
                    details_json=finding.details or {},
                    rule_version=finding.rule_version,
                )
            )
        try:
            if commit:
                await self._db.commit()
            else:
                await self._db.flush()
        except Exception:
            if commit:
                await self._db.rollback()
            raise
        return findings

    async def _duplicate_candidates(
        self,
        invoice: Invoice,
    ) -> tuple[DuplicateCandidate, ...]:
        statement = (
            select(Invoice)
            .where(
                Invoice.organization_id == invoice.organization_id,
                Invoice.id != invoice.id,
                Invoice.vendor_name.is_not(None),
            )
            .order_by(Invoice.created_at.desc(), Invoice.id.desc())
            .limit(MAX_DUPLICATE_CANDIDATES)
        )
        candidates = (await self._db.scalars(statement)).all()
        return tuple(
            DuplicateCandidate(
                candidate_id=str(candidate.id),
                vendor_name=candidate.vendor_name,
                invoice_number=candidate.invoice_number,
                invoice_date=candidate.invoice_date,
                total=candidate.total,
            )
            for candidate in candidates
        )


def _snapshot(invoice: Invoice, items: tuple[InvoiceItem, ...]) -> InvoiceSnapshot:
    return InvoiceSnapshot(
        document_type=invoice.document_type,
        vendor_name=invoice.vendor_name,
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        due_date=invoice.due_date,
        purchase_order_number=invoice.purchase_order_number,
        currency=invoice.currency,
        subtotal=invoice.subtotal,
        discount_total=invoice.discount_total,
        tax_total=invoice.tax_total,
        total=invoice.total,
        payment_terms=invoice.payment_terms,
        line_items=tuple(
            InvoiceLineSnapshot(
                position=item.position,
                description=item.description,
                quantity=item.quantity,
                unit_price=item.unit_price,
                tax_rate=item.tax_rate,
                line_total=item.line_total,
            )
            for item in items
        ),
    )


def _policy_tolerance(settings_json: dict[str, Any]) -> Decimal:
    raw = settings_json.get("validation_tolerance")
    if raw is None:
        return DEFAULT_TOLERANCE
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, ValueError):
        return DEFAULT_TOLERANCE
    if not value.is_finite() or value < 0 or value > Decimal("1000"):
        return DEFAULT_TOLERANCE
    return value
