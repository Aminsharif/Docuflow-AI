"""Validation registry that runs rules in a stable, deterministic order."""

from collections.abc import Iterable

from app.validation.base import (
    SEVERITY_ORDER,
    InvoiceSnapshot,
    ValidationContext,
    ValidationFinding,
    ValidationReport,
    ValidationRule,
)
from app.validation.rules import (
    CurrencyRule,
    DuplicateCandidateRule,
    InvoiceDateRule,
    LineItemArithmeticRule,
    LineItemCompletenessRule,
    LineItemTaxRateRule,
    RequiredFieldsRule,
    TaxRule,
    TotalsArithmeticRule,
)

DEFAULT_RULES: tuple[ValidationRule, ...] = (
    RequiredFieldsRule(),
    TotalsArithmeticRule(),
    LineItemArithmeticRule(),
    LineItemCompletenessRule(),
    LineItemTaxRateRule(),
    InvoiceDateRule(),
    CurrencyRule(),
    TaxRule(),
    DuplicateCandidateRule(),
)


class ValidationRegistry:
    """Run a fixed set of rules and return findings in presentation order."""

    def __init__(self, rules: Iterable[ValidationRule] | None = None) -> None:
        self._rules = tuple(DEFAULT_RULES if rules is None else rules)

    @property
    def rules(self) -> tuple[ValidationRule, ...]:
        return self._rules

    def validate(
        self,
        invoice: InvoiceSnapshot,
        context: ValidationContext | None = None,
    ) -> ValidationReport:
        resolved = context or ValidationContext()
        collected: list[tuple[int, ValidationFinding]] = []
        for order, rule in enumerate(self._rules):
            collected.extend((order, finding) for finding in rule.evaluate(invoice, resolved))

        collected.sort(
            key=lambda pair: (
                SEVERITY_ORDER[pair[1].severity],
                pair[0],
                pair[1].field_path or "",
                pair[1].rule_code,
            )
        )
        return ValidationReport(tuple(finding for _, finding in collected))


def validate_invoice(
    invoice: InvoiceSnapshot,
    context: ValidationContext | None = None,
) -> ValidationReport:
    """Validate with the default rule set."""
    return ValidationRegistry().validate(invoice, context)
