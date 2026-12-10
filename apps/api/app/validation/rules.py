"""Deterministic invoice validation rules.

Every rule is pure: it reads an ``InvoiceSnapshot`` plus ``ValidationContext`` and
returns explainable findings. No database, network or provider access belongs here.
"""

import re
from datetime import timedelta
from decimal import Decimal

from app.validation.base import (
    DuplicateCandidate,
    InvoiceLineSnapshot,
    InvoiceSnapshot,
    ValidationContext,
    ValidationFinding,
    ValidationSeverity,
    format_decimal,
)

_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")
_INVOICE_TYPES = frozenset({"invoice", "credit_note"})
_REQUIRED_FIELDS: tuple[tuple[str, str], ...] = (
    ("vendor_name", "Vendor name"),
    ("invoice_number", "Invoice number"),
    ("invoice_date", "Invoice date"),
    ("currency", "Currency"),
    ("total", "Total"),
)
_MAX_TERM_DAYS = 365
_FUTURE_GRACE_DAYS = 1


def _is_blank(value: object | None) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _normalize_text(value: str) -> str:
    return re.sub(r"[^0-9a-z]+", "", value.casefold())


class RequiredFieldsRule:
    code = "required"
    version = "1.0"

    def evaluate(
        self,
        invoice: InvoiceSnapshot,
        context: ValidationContext,
    ) -> list[ValidationFinding]:
        findings: list[ValidationFinding] = []
        if invoice.document_type not in _INVOICE_TYPES:
            findings.append(
                ValidationFinding(
                    rule_code="document_type.unknown",
                    severity=ValidationSeverity.WARNING,
                    message=(
                        "The document type is not recognised as an invoice or credit note; "
                        "confirm it during review."
                    ),
                    field_path="document_type",
                    actual=invoice.document_type,
                    rule_version=self.version,
                )
            )

        for field_name, label in _REQUIRED_FIELDS:
            value = getattr(invoice, field_name)
            if _is_blank(value):
                findings.append(
                    ValidationFinding(
                        rule_code=f"required.{field_name}",
                        severity=ValidationSeverity.ERROR,
                        message=f"{label} is required and could not be extracted.",
                        field_path=field_name,
                        expected=f"A non-empty {field_name.replace('_', ' ')}",
                        actual=None,
                        rule_version=self.version,
                    )
                )
        return findings


class TotalsArithmeticRule:
    code = "totals.arithmetic"
    version = "1.0"

    def evaluate(
        self,
        invoice: InvoiceSnapshot,
        context: ValidationContext,
    ) -> list[ValidationFinding]:
        if invoice.subtotal is None or invoice.total is None:
            return []

        discount = invoice.discount_total or Decimal(0)
        tax = invoice.tax_total or Decimal(0)
        expected = invoice.subtotal - discount + tax
        difference = abs(expected - invoice.total)
        if difference <= context.tolerance:
            return []

        return [
            ValidationFinding(
                rule_code="totals.arithmetic_mismatch",
                severity=ValidationSeverity.ERROR,
                message=(
                    "Subtotal minus discount plus tax does not match the invoice total "
                    f"within {format_decimal(context.tolerance)}."
                ),
                field_path="total",
                expected=format_decimal(expected),
                actual=format_decimal(invoice.total),
                rule_version=self.version,
                details={
                    "subtotal": format_decimal(invoice.subtotal),
                    "discount_total": format_decimal(discount),
                    "tax_total": format_decimal(tax),
                    "difference": format_decimal(difference),
                    "tolerance": format_decimal(context.tolerance),
                },
            )
        ]


class LineItemArithmeticRule:
    code = "line_item.arithmetic"
    version = "1.0"

    def evaluate(
        self,
        invoice: InvoiceSnapshot,
        context: ValidationContext,
    ) -> list[ValidationFinding]:
        findings: list[ValidationFinding] = []
        for item in invoice.line_items:
            if item.quantity is None or item.unit_price is None or item.line_total is None:
                continue
            expected = item.quantity * item.unit_price
            difference = abs(expected - item.line_total)
            if difference <= context.tolerance:
                continue
            findings.append(
                ValidationFinding(
                    rule_code="line_item.arithmetic_mismatch",
                    severity=ValidationSeverity.ERROR,
                    message=(
                        f"Line {item.position}: quantity times unit price does not match "
                        f"the line total within {format_decimal(context.tolerance)}."
                    ),
                    field_path=f"line_items[{item.position}].line_total",
                    expected=format_decimal(expected),
                    actual=format_decimal(item.line_total),
                    rule_version=self.version,
                    details={
                        "position": item.position,
                        "quantity": format_decimal(item.quantity),
                        "unit_price": format_decimal(item.unit_price),
                        "difference": format_decimal(difference),
                    },
                )
            )
        return findings


class LineItemCompletenessRule:
    code = "line_item.complete"
    version = "1.0"

    def evaluate(
        self,
        invoice: InvoiceSnapshot,
        context: ValidationContext,
    ) -> list[ValidationFinding]:
        findings: list[ValidationFinding] = []
        for item in invoice.line_items:
            missing = _missing_line_fields(item)
            if not missing:
                continue
            findings.append(
                ValidationFinding(
                    rule_code="line_item.incomplete",
                    severity=ValidationSeverity.WARNING,
                    message=(
                        f"Line {item.position} is missing {', '.join(missing)}; "
                        "confirm the line during review."
                    ),
                    field_path=f"line_items[{item.position}]",
                    rule_version=self.version,
                    details={"position": item.position, "missing_fields": missing},
                )
            )
        return findings


class LineItemTaxRateRule:
    code = "line_item.tax_rate"
    version = "1.0"

    def evaluate(
        self,
        invoice: InvoiceSnapshot,
        context: ValidationContext,
    ) -> list[ValidationFinding]:
        findings: list[ValidationFinding] = []
        for item in invoice.line_items:
            if item.tax_rate is None:
                continue
            if Decimal(0) <= item.tax_rate <= Decimal(100):
                continue
            findings.append(
                ValidationFinding(
                    rule_code="line_item.tax_rate_out_of_range",
                    severity=ValidationSeverity.ERROR,
                    message=(f"Line {item.position}: tax rate must be between 0 and 100 percent."),
                    field_path=f"line_items[{item.position}].tax_rate",
                    expected="0 to 100",
                    actual=format_decimal(item.tax_rate),
                    rule_version=self.version,
                    details={"position": item.position},
                )
            )
        return findings


class InvoiceDateRule:
    code = "dates"
    version = "1.0"

    def evaluate(
        self,
        invoice: InvoiceSnapshot,
        context: ValidationContext,
    ) -> list[ValidationFinding]:
        if invoice.invoice_date is None:
            return []

        findings: list[ValidationFinding] = []
        if invoice.invoice_date > context.today + timedelta(days=_FUTURE_GRACE_DAYS):
            findings.append(
                ValidationFinding(
                    rule_code="date.invoice_in_future",
                    severity=ValidationSeverity.WARNING,
                    message=(
                        "The invoice date is in the future; confirm that the date was "
                        "extracted correctly."
                    ),
                    field_path="invoice_date",
                    expected=f"On or before {context.today.isoformat()}",
                    actual=invoice.invoice_date.isoformat(),
                    rule_version=self.version,
                )
            )

        if invoice.due_date is not None:
            if invoice.due_date < invoice.invoice_date:
                findings.append(
                    ValidationFinding(
                        rule_code="date.due_before_invoice",
                        severity=ValidationSeverity.WARNING,
                        message="The due date is earlier than the invoice date.",
                        field_path="due_date",
                        expected=f"On or after {invoice.invoice_date.isoformat()}",
                        actual=invoice.due_date.isoformat(),
                        rule_version=self.version,
                    )
                )
            elif (invoice.due_date - invoice.invoice_date).days > _MAX_TERM_DAYS:
                findings.append(
                    ValidationFinding(
                        rule_code="date.due_too_far",
                        severity=ValidationSeverity.WARNING,
                        message=("The payment term is longer than 365 days; confirm the due date."),
                        field_path="due_date",
                        expected="At most 365 days after the invoice date",
                        actual=invoice.due_date.isoformat(),
                        rule_version=self.version,
                        details={"term_days": (invoice.due_date - invoice.invoice_date).days},
                    )
                )
        return findings


class CurrencyRule:
    code = "currency"
    version = "1.0"

    def evaluate(
        self,
        invoice: InvoiceSnapshot,
        context: ValidationContext,
    ) -> list[ValidationFinding]:
        if invoice.currency is None:
            return []

        findings: list[ValidationFinding] = []
        if not _CURRENCY_PATTERN.fullmatch(invoice.currency):
            findings.append(
                ValidationFinding(
                    rule_code="currency.invalid_code",
                    severity=ValidationSeverity.ERROR,
                    message="Currency must be a three-letter uppercase ISO 4217 code.",
                    field_path="currency",
                    expected="Three-letter ISO 4217 code",
                    actual=invoice.currency,
                    rule_version=self.version,
                )
            )
            return findings

        default_currency = context.organization_default_currency
        if default_currency is not None and invoice.currency != default_currency.upper():
            findings.append(
                ValidationFinding(
                    rule_code="currency.default_mismatch",
                    severity=ValidationSeverity.INFO,
                    message=(
                        "The invoice currency differs from the organization default; "
                        "confirm that this is expected."
                    ),
                    field_path="currency",
                    expected=default_currency.upper(),
                    actual=invoice.currency,
                    rule_version=self.version,
                )
            )
        return findings


class TaxRule:
    code = "tax"
    version = "1.0"

    def evaluate(
        self,
        invoice: InvoiceSnapshot,
        context: ValidationContext,
    ) -> list[ValidationFinding]:
        tax = invoice.tax_total
        if tax is None:
            return []

        findings: list[ValidationFinding] = []
        if tax < 0:
            findings.append(
                ValidationFinding(
                    rule_code="tax.negative",
                    severity=ValidationSeverity.WARNING,
                    message=("Tax is negative; confirm that this is a credit note or correction."),
                    field_path="tax_total",
                    expected="Zero or greater",
                    actual=format_decimal(tax),
                    rule_version=self.version,
                )
            )

        if invoice.total is not None and invoice.total >= 0 and tax > invoice.total:
            findings.append(
                ValidationFinding(
                    rule_code="tax.exceeds_total",
                    severity=ValidationSeverity.WARNING,
                    message="Tax is greater than the invoice total.",
                    field_path="tax_total",
                    expected=f"At most {format_decimal(invoice.total)}",
                    actual=format_decimal(tax),
                    rule_version=self.version,
                )
            )

        if invoice.subtotal is None:
            findings.append(
                ValidationFinding(
                    rule_code="tax.unverifiable",
                    severity=ValidationSeverity.WARNING,
                    message="Tax cannot be checked without a subtotal.",
                    field_path="tax_total",
                    actual=format_decimal(tax),
                    rule_version=self.version,
                )
            )
        return findings


class DuplicateCandidateRule:
    code = "duplicate.candidate"
    version = "1.0"

    def evaluate(
        self,
        invoice: InvoiceSnapshot,
        context: ValidationContext,
    ) -> list[ValidationFinding]:
        if context.max_duplicate_findings <= 0:
            return []

        vendor = _normalize_text(invoice.vendor_name or "")
        if not vendor:
            return []
        number = _normalize_text(invoice.invoice_number or "")

        findings: list[ValidationFinding] = []
        seen: set[str] = set()
        for candidate in context.duplicate_candidates:
            if candidate.candidate_id in seen:
                continue

            candidate_vendor = _normalize_text(candidate.vendor_name or "")
            if candidate_vendor != vendor:
                continue

            candidate_number = _normalize_text(candidate.invoice_number or "")
            same_number = bool(number) and number == candidate_number
            same_amount_and_date = (
                invoice.invoice_date is not None
                and candidate.invoice_date == invoice.invoice_date
                and invoice.total is not None
                and candidate.total is not None
                and abs(invoice.total - candidate.total) <= context.tolerance
            )
            if not (same_number or same_amount_and_date):
                continue

            seen.add(candidate.candidate_id)
            findings.append(
                ValidationFinding(
                    rule_code="duplicate.candidate",
                    severity=ValidationSeverity.WARNING,
                    message=(
                        "This invoice may duplicate an existing invoice "
                        f"({_candidate_label(candidate)}). Verify before approval."
                    ),
                    field_path="invoice_number",
                    rule_version=self.version,
                    details=_candidate_details(candidate),
                )
            )
            if len(findings) >= context.max_duplicate_findings:
                break
        return findings


def _missing_line_fields(item: InvoiceLineSnapshot) -> list[str]:
    missing: list[str] = []
    if _is_blank(item.description):
        missing.append("description")
    if item.quantity is None:
        missing.append("quantity")
    if item.unit_price is None:
        missing.append("unit_price")
    if item.line_total is None:
        missing.append("line_total")
    return missing


def _candidate_label(candidate: DuplicateCandidate) -> str:
    parts = []
    if candidate.invoice_number:
        parts.append(candidate.invoice_number)
    if candidate.invoice_date is not None:
        parts.append(candidate.invoice_date.isoformat())
    if candidate.total is not None:
        parts.append(format_decimal(candidate.total))
    return ", ".join(parts) or candidate.candidate_id


def _candidate_details(candidate: DuplicateCandidate) -> dict[str, object]:
    return {
        "candidate_id": candidate.candidate_id,
        "invoice_number": candidate.invoice_number,
        "invoice_date": (
            candidate.invoice_date.isoformat() if candidate.invoice_date is not None else None
        ),
        "total": format_decimal(candidate.total) if candidate.total is not None else None,
        "vendor_name": candidate.vendor_name,
    }
