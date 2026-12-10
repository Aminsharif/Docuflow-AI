"""Validation domain types, policy context and rule contract."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any, Protocol


class ValidationSeverity(StrEnum):
    """How serious a finding is for review and approval."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


SEVERITY_ORDER: dict[ValidationSeverity, int] = {
    ValidationSeverity.ERROR: 0,
    ValidationSeverity.WARNING: 1,
    ValidationSeverity.INFO: 2,
}


@dataclass(frozen=True)
class InvoiceLineSnapshot:
    """One invoice line as it should be validated (no ORM dependency)."""

    position: int = 1
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    tax_rate: Decimal | None = None
    line_total: Decimal | None = None


@dataclass(frozen=True)
class InvoiceSnapshot:
    """Normalized invoice values passed to deterministic rules.

    Rules never load data or call providers; callers build this snapshot from the
    persisted invoice or an edited draft.
    """

    document_type: str = "invoice"
    vendor_name: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    purchase_order_number: str | None = None
    currency: str | None = None
    subtotal: Decimal | None = None
    discount_total: Decimal | None = None
    tax_total: Decimal | None = None
    total: Decimal | None = None
    payment_terms: str | None = None
    line_items: tuple[InvoiceLineSnapshot, ...] = ()


@dataclass(frozen=True)
class DuplicateCandidate:
    """An existing invoice summary offered to the duplicate rule.

    The repository performs the organization-scoped lookup; the rule only compares
    deterministic, normalized values.
    """

    candidate_id: str
    vendor_name: str | None
    invoice_number: str | None
    invoice_date: date | None
    total: Decimal | None


@dataclass(frozen=True)
class ValidationContext:
    """Policy and reference data for one validation run."""

    organization_default_currency: str | None = None
    tolerance: Decimal = Decimal("0.01")
    today: date = field(default_factory=date.today)
    duplicate_candidates: tuple[DuplicateCandidate, ...] = ()
    max_duplicate_findings: int = 3

    def __post_init__(self) -> None:
        if self.tolerance < 0:
            raise ValueError("Validation tolerance must be zero or greater.")
        if self.max_duplicate_findings < 0:
            raise ValueError("max_duplicate_findings must be zero or greater.")


@dataclass(frozen=True)
class ValidationFinding:
    """One explainable rule result."""

    rule_code: str
    severity: ValidationSeverity
    message: str
    field_path: str | None = None
    expected: str | None = None
    actual: str | None = None
    rule_version: str = "1.0"
    details: dict[str, Any] | None = None


@dataclass(frozen=True)
class ValidationReport:
    """Ordered findings from one deterministic validation run."""

    findings: tuple[ValidationFinding, ...]

    @property
    def error_count(self) -> int:
        return sum(1 for item in self.findings if item.severity is ValidationSeverity.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for item in self.findings if item.severity is ValidationSeverity.WARNING)

    @property
    def info_count(self) -> int:
        return sum(1 for item in self.findings if item.severity is ValidationSeverity.INFO)

    @property
    def has_errors(self) -> bool:
        return self.error_count > 0

    @property
    def requires_review(self) -> bool:
        return any(item.severity is not ValidationSeverity.INFO for item in self.findings)

    @property
    def is_clean(self) -> bool:
        return not self.findings


class ValidationRule(Protocol):
    """A pure, independently testable validation rule."""

    code: str
    version: str

    def evaluate(
        self,
        invoice: InvoiceSnapshot,
        context: ValidationContext,
    ) -> list[ValidationFinding]: ...


def format_decimal(value: Decimal) -> str:
    """Render a Decimal without exponent notation, preserving at least two decimals."""
    text = format(value, "f")
    whole, separator, fraction = text.partition(".")
    if not separator:
        return f"{whole}.00"
    trimmed = fraction.rstrip("0")
    if len(trimmed) < 2:
        trimmed = trimmed.ljust(2, "0")
    return f"{whole}.{trimmed}"
