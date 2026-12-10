# Deterministic Validation

Task 3.1 implements the rule engine. Rules are pure functions over a normalized invoice
snapshot: no database, network, provider or clock access. Persistence and the HTTP API arrive in
task 3.2.

The AI extracts; validation is deterministic code. A finding never approves, rejects or triggers
an external action.

## Contract

```python
from app.validation import InvoiceSnapshot, ValidationContext, validate_invoice

report = validate_invoice(snapshot, context)
report.findings   # ordered tuple of ValidationFinding
report.has_errors # True when any severity == error
```

`InvoiceSnapshot` and `InvoiceLineSnapshot` carry the same normalized fields as the `invoices` and
`invoice_items` tables (Decimal money, `date` values, nullable text). `ValidationContext` supplies
policy and reference data:

| Field | Default | Purpose |
|---|---|---|
| `organization_default_currency` | `None` | Informational mismatch check |
| `tolerance` | `0.01` | Absolute money tolerance for arithmetic and duplicate amounts |
| `today` | `date.today()` | Injected date for deterministic tests |
| `duplicate_candidates` | `()` | Organization-scoped invoice summaries from the caller |
| `max_duplicate_findings` | `3` | Bound on duplicate warnings per run |

Rules can be replaced with `ValidationRegistry(rules)`; the default registry runs the rules below
in a fixed order.

## Findings

`ValidationFinding` contains:

- `rule_code` — stable identifier (for example `totals.arithmetic_mismatch`);
- `severity` — `info`, `warning` or `error`;
- human-readable `message`;
- `field_path` — `invoice_number`, `total`, `line_items[2].line_total`, etc.;
- optional `expected` / `actual` strings;
- `rule_version` (currently `1.0`);
- optional `details` for the future `details_json` column.

Findings are sorted by severity (`error`, `warning`, `info`), then rule order, field path and rule
code. The same input and context always produce the same ordered report.

## Rules

| Rule code | Severity | Check |
|---|---|---|
| `document_type.unknown` | warning | Not an invoice or credit note |
| `required.vendor_name` | error | Missing/blank vendor |
| `required.invoice_number` | error | Missing/blank invoice number |
| `required.invoice_date` | error | Missing invoice date |
| `required.currency` | error | Missing currency |
| `required.total` | error | Missing total |
| `totals.arithmetic_mismatch` | error | `subtotal - discount + tax != total` beyond tolerance |
| `line_item.arithmetic_mismatch` | error | `quantity * unit_price != line_total` beyond tolerance |
| `line_item.incomplete` | warning | Missing description, quantity, unit price or line total |
| `line_item.tax_rate_out_of_range` | error | Rate outside 0–100 percent |
| `date.invoice_in_future` | warning | Invoice date more than one day after `today` |
| `date.due_before_invoice` | warning | Due date earlier than invoice date |
| `date.due_too_far` | warning | Payment term longer than 365 days |
| `currency.invalid_code` | error | Not three uppercase letters |
| `currency.default_mismatch` | info | Differs from organization default |
| `tax.negative` | warning | Negative tax (possible credit note) |
| `tax.exceeds_total` | warning | Tax greater than a non-negative total |
| `tax.unverifiable` | warning | Tax present without subtotal |
| `duplicate.candidate` | warning | Same normalized vendor plus number, or same vendor/date/amount |

### Required fields

Required checks always run for invoices and credit notes. Unknown document types receive a warning
in addition to the required-field results, so a reviewer confirms what the document is.

### Arithmetic

Missing subtotal or total skips the total check; the required-field rule reports the gap. Missing
tax or discount is treated as zero, so a tax-free invoice can still balance. The comparison is an
absolute tolerance in currency units (default `0.01`), which allows normal per-line rounding.

Line arithmetic is skipped when quantity, unit price or line total is absent. Optional line fields
therefore do not create arithmetic errors; the completeness rule warns instead.

### Dates

Dates are never treated as impossible by the engine because the snapshot uses `date` values. The
rules only flag suspicious relationships: future issue dates, due dates before issue dates and
terms longer than a year. One day of future grace absorbs timezone differences.

### Duplicate candidates

The repository (task 3.2+) performs the organization-scoped lookup and passes summaries. The rule
normalizes vendor and invoice number by removing non-alphanumeric characters and casefolding.
A candidate matches when:

1. normalized vendor and normalized invoice number match; or
2. vendor matches and both date and total match within tolerance.

Blank vendors never match. Findings are warnings, bounded per `max_duplicate_findings`, and carry
the candidate id/number/date/total in `details`. Duplicate detection is advisory; it cannot block
or approve by itself.

### Currency and tax

Currency is checked for three uppercase letters only. A difference from the organization default
is informational, not an error, because foreign-currency invoices are legitimate. Tax rules avoid
country-specific assumptions: they flag negative tax, tax above the total and unverifiable tax
when no subtotal exists.

## Persistence and orchestration

`ValidationService` (`apps/api/app/services/validation.py`) bridges the pure engine and PostgreSQL:

1. loads the normalized invoice and its line items;
2. reads the organization default currency and optional
   `settings_json.validation_tolerance` (invalid values fall back to `0.01`);
3. builds bounded duplicate candidates from up to 200 recent invoices in the same organization,
   excluding the current invoice;
4. runs the default rule registry;
5. deletes previous `validation_results` for the document and inserts the new findings in one
   transaction.

Findings are sorted by severity before the `VALIDATION_MAX_RESULTS` cap (default 500), so the most
serious results survive truncation. Re-running replaces all rows: there is no history table for
validation in Release 1.

Extraction runs validation synchronously after the invoice is persisted. If validation storage
fails, the extraction job retries; a retry detects the existing invoice and completes the missing
validation instead of extracting again. `POST /documents/{id}/revalidate` performs the same
replace in a request, and a successful `PATCH /documents/{id}/invoice` revalidates in the same
edit transaction. Nothing in this path changes the document status, approves, rejects or calls an
external service.

## API

| Method | Path | Permission |
|---|---|---|
| GET | `/documents/{id}/validation` | `documents.read` |
| POST | `/documents/{id}/revalidate` | `documents.process` |

The response includes `document_id`, `invoice_id`, the invoice `version`, ordered findings,
severity counts and `has_errors`. A document without an extracted invoice returns
`409 invoice_not_found`. See [`../api/VALIDATION.md`](../api/VALIDATION.md).

## Tests

`apps/api/tests/test_validation.py` covers every rule, expected/actual values, field paths,
tolerance boundaries, error/warning/info ordering, duplicate normalization and bounding,
deterministic repeat runs, rule versions and single-rule registries.

`apps/api/tests/test_validation_persistence.py` covers clean runs, stored details, line items,
replacement on re-run, organization-scoped duplicates, organization tolerance and result caps.
`test_validation_routes.py` covers read/revalidate, permissions, cross-tenant hiding, missing
invoices and authentication. `test_processing.py` verifies extraction stores findings.

```bash
cd apps/api
uv run pytest tests/test_validation.py tests/test_validation_persistence.py \
  tests/test_validation_routes.py
```

## Not implemented yet

- Organization policy overrides beyond `validation_tolerance`.
- Validation history and `validated_at` metadata (only current findings are stored).
- Review UI presentation and approval blocking rules (3.4–3.5).
- Duplicate lookup is bounded to the 200 most recent organization invoices.
