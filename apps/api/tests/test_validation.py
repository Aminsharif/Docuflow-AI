"""Deterministic validation rule tests."""

from datetime import date
from decimal import Decimal

import pytest

from app.validation import (
    DuplicateCandidate,
    InvoiceLineSnapshot,
    InvoiceSnapshot,
    ValidationContext,
    ValidationRegistry,
    ValidationReport,
    ValidationSeverity,
    validate_invoice,
)
from app.validation.rules import RequiredFieldsRule

TODAY = date(2026, 12, 10)


def _line(**overrides: object) -> InvoiceLineSnapshot:
    values: dict[str, object] = {
        "position": 1,
        "description": "Demo widget",
        "quantity": Decimal("2"),
        "unit_price": Decimal("50.00"),
        "tax_rate": Decimal("5"),
        "line_total": Decimal("100.00"),
    }
    return InvoiceLineSnapshot(**{**values, **overrides})  # type: ignore[arg-type]


def _invoice(**overrides: object) -> InvoiceSnapshot:
    values: dict[str, object] = {
        "document_type": "invoice",
        "vendor_name": "Demo Supplies Ltd",
        "invoice_number": "DEMO-2026-001",
        "invoice_date": date(2026, 12, 1),
        "due_date": date(2026, 12, 31),
        "purchase_order_number": "PO-DEMO-42",
        "currency": "USD",
        "subtotal": Decimal("100.00"),
        "discount_total": None,
        "tax_total": Decimal("5.00"),
        "total": Decimal("105.00"),
        "payment_terms": "Net 30",
        "line_items": (_line(),),
    }
    return InvoiceSnapshot(**{**values, **overrides})  # type: ignore[arg-type]


def _context(**overrides: object) -> ValidationContext:
    values: dict[str, object] = {
        "organization_default_currency": "USD",
        "today": TODAY,
    }
    return ValidationContext(**{**values, **overrides})  # type: ignore[arg-type]


def _codes(report: ValidationReport) -> list[str]:
    return [finding.rule_code for finding in report.findings]


def test_clean_invoice_has_no_findings() -> None:
    report = validate_invoice(_invoice(), _context())

    assert report.findings == ()
    assert report.is_clean
    assert not report.has_errors
    assert not report.requires_review


def test_missing_required_fields_are_errors_with_field_paths() -> None:
    report = validate_invoice(
        _invoice(
            vendor_name="  ",
            invoice_number=None,
            invoice_date=None,
            currency=None,
            total=None,
        ),
        _context(),
    )

    assert set(_codes(report)) == {
        "required.vendor_name",
        "required.invoice_number",
        "required.invoice_date",
        "required.currency",
        "required.total",
    }
    assert all(finding.severity is ValidationSeverity.ERROR for finding in report.findings)
    paths = {finding.field_path for finding in report.findings}
    assert paths == {"vendor_name", "invoice_number", "invoice_date", "currency", "total"}
    assert report.error_count == 5


def test_unknown_document_type_is_a_warning() -> None:
    report = validate_invoice(_invoice(document_type="unknown"), _context())

    assert _codes(report) == ["document_type.unknown"]
    assert report.findings[0].severity is ValidationSeverity.WARNING


def test_total_mismatch_is_an_error_with_expected_and_actual() -> None:
    report = validate_invoice(_invoice(total=Decimal("106.00")), _context())

    finding = next(
        item for item in report.findings if item.rule_code == "totals.arithmetic_mismatch"
    )
    assert finding.severity is ValidationSeverity.ERROR
    assert finding.field_path == "total"
    assert finding.expected == "105.00"
    assert finding.actual == "106.00"
    assert finding.details is not None
    assert finding.details["difference"] == "1.00"


def test_discount_is_included_in_the_expected_total() -> None:
    report = validate_invoice(
        _invoice(
            subtotal=Decimal("100.00"),
            discount_total=Decimal("10.00"),
            tax_total=Decimal("4.50"),
            total=Decimal("94.50"),
        ),
        _context(),
    )

    assert not report.has_errors


def test_total_tolerance_is_inclusive() -> None:
    within = validate_invoice(_invoice(total=Decimal("105.01")), _context())
    outside = validate_invoice(_invoice(total=Decimal("105.02")), _context())

    assert not within.has_errors
    assert any(item.rule_code == "totals.arithmetic_mismatch" for item in outside.findings)


def test_arithmetic_is_skipped_when_subtotal_is_missing() -> None:
    report = validate_invoice(_invoice(subtotal=None), _context())

    assert not any(item.rule_code == "totals.arithmetic_mismatch" for item in report.findings)


def test_line_item_arithmetic_mismatch_uses_positioned_path() -> None:
    report = validate_invoice(
        _invoice(line_items=(_line(line_total=Decimal("120.00")),)),
        _context(),
    )

    finding = next(
        item for item in report.findings if item.rule_code == "line_item.arithmetic_mismatch"
    )
    assert finding.severity is ValidationSeverity.ERROR
    assert finding.field_path == "line_items[1].line_total"
    assert finding.expected == "100.00"
    assert finding.actual == "120.00"


def test_line_item_rounding_within_tolerance_passes() -> None:
    report = validate_invoice(
        _invoice(
            line_items=(
                _line(
                    quantity=Decimal("3"),
                    unit_price=Decimal("33.3333"),
                    line_total=Decimal("100.00"),
                ),
            )
        ),
        _context(),
    )

    assert not any("line_item.arithmetic" in item for item in _codes(report))


def test_incomplete_line_item_is_a_warning() -> None:
    report = validate_invoice(
        _invoice(line_items=(_line(description=None, quantity=None, line_total=None),)),
        _context(),
    )

    finding = next(item for item in report.findings if item.rule_code == "line_item.incomplete")
    assert finding.severity is ValidationSeverity.WARNING
    assert finding.field_path == "line_items[1]"
    assert finding.details is not None
    assert finding.details["missing_fields"] == ["description", "quantity", "line_total"]


def test_tax_rate_outside_percentage_range_is_an_error() -> None:
    high = validate_invoice(_invoice(line_items=(_line(tax_rate=Decimal("101")),)), _context())
    negative = validate_invoice(
        _invoice(line_items=(_line(tax_rate=Decimal("-1")),)),
        _context(),
    )

    assert any(item.rule_code == "line_item.tax_rate_out_of_range" for item in high.findings)
    assert any(item.rule_code == "line_item.tax_rate_out_of_range" for item in negative.findings)


def test_due_date_before_invoice_is_a_warning() -> None:
    report = validate_invoice(_invoice(due_date=date(2026, 11, 30)), _context())

    finding = next(item for item in report.findings if item.rule_code == "date.due_before_invoice")
    assert finding.severity is ValidationSeverity.WARNING
    assert finding.actual == "2026-11-30"


def test_future_invoice_date_is_a_warning_with_one_day_grace() -> None:
    same_day = validate_invoice(_invoice(invoice_date=TODAY), _context())
    tomorrow = validate_invoice(_invoice(invoice_date=date(2026, 12, 11)), _context())
    later = validate_invoice(_invoice(invoice_date=date(2026, 12, 20)), _context())

    assert not any(item.rule_code == "date.invoice_in_future" for item in same_day.findings)
    assert not any(item.rule_code == "date.invoice_in_future" for item in tomorrow.findings)
    assert any(item.rule_code == "date.invoice_in_future" for item in later.findings)


def test_long_payment_term_is_a_warning() -> None:
    report = validate_invoice(
        _invoice(invoice_date=date(2026, 1, 1), due_date=date(2027, 2, 1)),
        _context(),
    )

    finding = next(item for item in report.findings if item.rule_code == "date.due_too_far")
    assert finding.details == {"term_days": 396}


def test_invalid_currency_is_an_error() -> None:
    report = validate_invoice(_invoice(currency="usd"), _context())

    finding = next(item for item in report.findings if item.rule_code == "currency.invalid_code")
    assert finding.severity is ValidationSeverity.ERROR


def test_currency_default_mismatch_is_informational() -> None:
    report = validate_invoice(_invoice(currency="EUR"), _context())

    finding = next(
        item for item in report.findings if item.rule_code == "currency.default_mismatch"
    )
    assert finding.severity is ValidationSeverity.INFO
    assert finding.expected == "USD"
    assert finding.actual == "EUR"


def test_negative_tax_is_a_warning() -> None:
    report = validate_invoice(
        _invoice(tax_total=Decimal("-5.00"), total=Decimal("95.00")),
        _context(),
    )

    assert any(item.rule_code == "tax.negative" for item in report.findings)


def test_tax_greater_than_total_is_a_warning() -> None:
    report = validate_invoice(
        _invoice(subtotal=Decimal("-1.00"), tax_total=Decimal("5.00"), total=Decimal("4.00")),
        _context(),
    )

    assert any(item.rule_code == "tax.exceeds_total" for item in report.findings)


def test_tax_without_subtotal_is_a_warning() -> None:
    report = validate_invoice(_invoice(subtotal=None), _context())

    assert any(item.rule_code == "tax.unverifiable" for item in report.findings)


def test_duplicate_by_normalized_number_and_vendor() -> None:
    candidate = DuplicateCandidate(
        candidate_id="existing-1",
        vendor_name=" demo supplies ltd ",
        invoice_number="demo 2026 001",
        invoice_date=date(2026, 11, 1),
        total=Decimal("90.00"),
    )

    report = validate_invoice(
        _invoice(),
        _context(duplicate_candidates=(candidate,)),
    )

    finding = next(item for item in report.findings if item.rule_code == "duplicate.candidate")
    assert finding.severity is ValidationSeverity.WARNING
    assert finding.field_path == "invoice_number"
    assert finding.details is not None
    assert finding.details["candidate_id"] == "existing-1"


def test_duplicate_by_same_date_amount_and_vendor() -> None:
    candidate = DuplicateCandidate(
        candidate_id="existing-2",
        vendor_name="Demo Supplies Ltd",
        invoice_number="OTHER-999",
        invoice_date=date(2026, 12, 1),
        total=Decimal("105.00"),
    )

    report = validate_invoice(_invoice(), _context(duplicate_candidates=(candidate,)))

    assert any(item.rule_code == "duplicate.candidate" for item in report.findings)


def test_duplicate_requires_matching_vendor() -> None:
    candidate = DuplicateCandidate(
        candidate_id="existing-3",
        vendor_name="Another Vendor",
        invoice_number="DEMO-2026-001",
        invoice_date=date(2026, 12, 1),
        total=Decimal("105.00"),
    )

    report = validate_invoice(_invoice(), _context(duplicate_candidates=(candidate,)))

    assert not any(item.rule_code == "duplicate.candidate" for item in report.findings)


def test_duplicate_findings_are_bounded() -> None:
    candidates = tuple(
        DuplicateCandidate(
            candidate_id=f"existing-{index}",
            vendor_name="Demo Supplies Ltd",
            invoice_number="DEMO-2026-001",
            invoice_date=date(2026, 12, 1),
            total=Decimal("105.00"),
        )
        for index in range(5)
    )

    report = validate_invoice(_invoice(), _context(duplicate_candidates=candidates))

    duplicates = [item for item in report.findings if item.rule_code == "duplicate.candidate"]
    assert len(duplicates) == 3


def test_duplicate_rule_is_skipped_without_vendor() -> None:
    candidate = DuplicateCandidate(
        candidate_id="existing-4",
        vendor_name="Demo Supplies Ltd",
        invoice_number="DEMO-2026-001",
        invoice_date=date(2026, 12, 1),
        total=Decimal("105.00"),
    )

    report = validate_invoice(
        _invoice(vendor_name=None),
        _context(duplicate_candidates=(candidate,)),
    )

    assert not any(item.rule_code == "duplicate.candidate" for item in report.findings)


def test_findings_are_ordered_by_severity() -> None:
    report = validate_invoice(
        _invoice(
            vendor_name=None,
            currency="EUR",
            total=Decimal("106.00"),
            due_date=date(2026, 11, 30),
        ),
        _context(),
    )

    severities = [item.severity for item in report.findings]
    assert severities.index(ValidationSeverity.ERROR) < severities.index(ValidationSeverity.WARNING)
    assert severities.index(ValidationSeverity.WARNING) < severities.index(ValidationSeverity.INFO)


def test_validation_is_deterministic() -> None:
    invoice = _invoice(total=Decimal("106.00"))
    first = validate_invoice(invoice, _context())
    second = validate_invoice(invoice, _context())

    assert first == second
    assert [item.rule_code for item in first.findings] == [
        item.rule_code for item in second.findings
    ]


def test_context_rejects_negative_tolerance() -> None:
    with pytest.raises(ValueError, match="tolerance"):
        _context(tolerance=Decimal("-0.01"))


def test_rules_expose_codes_and_versions() -> None:
    report = validate_invoice(_invoice(total=Decimal("106.00")), _context())
    registry = ValidationRegistry()

    assert registry.rules
    assert all(rule.code and rule.version for rule in registry.rules)
    assert all(finding.rule_version for finding in report.findings)


def test_registry_can_run_a_single_rule() -> None:
    registry = ValidationRegistry([RequiredFieldsRule()])
    report = registry.validate(_invoice(vendor_name=None, total=None), _context())

    assert {item.rule_code for item in report.findings} == {
        "required.vendor_name",
        "required.total",
    }
