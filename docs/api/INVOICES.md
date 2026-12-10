# Invoice API

Task 3.3 exposes the normalized invoice for review and supports controlled edits with optimistic
concurrency. Edits are deterministic data changes only: they never approve, reject, call a
provider or trigger automation.

## Endpoints

| Method | Path | Permission |
|---|---|---|
| GET | `/api/v1/documents/{document_id}/invoice` | `documents.read` |
| PATCH | `/api/v1/documents/{document_id}/invoice` | `documents.edit` |

GET is available to every role with document access. PATCH is available to Owner, Admin and
Reviewer. Approver and Viewer receive `403`; roles can be expanded later with approval workflow.
CSRF is required for PATCH.

## Read response

```json
{
  "id": "…",
  "organization_id": "…",
  "document_id": "…",
  "document_type": "invoice",
  "vendor_name": "Demo Supplies Ltd",
  "vendor_address": null,
  "vendor_tax_id": "GB123",
  "invoice_number": "DEMO-2026-001",
  "invoice_date": "2026-01-15",
  "due_date": "2026-02-14",
  "purchase_order_number": "PO-7",
  "currency": "USD",
  "subtotal": "120.00",
  "discount_total": null,
  "tax_total": "6.00",
  "total": "126.00",
  "payment_terms": "Net 30",
  "version": 1,
  "created_at": "2026-…",
  "updated_at": "2026-…",
  "line_items": [
    {
      "position": 1,
      "description": "Widget",
      "quantity": "2.00",
      "unit_price": "50.00",
      "tax_rate": "5.00",
      "line_total": "100.00"
    }
  ]
}
```

Money and quantity values are JSON strings with at least two fractional digits. The API never
returns storage keys or provider payloads.

## Edit request

```json
{
  "version": 1,
  "reason": "corrected total from the source PDF",
  "total": "127.00",
  "vendor_tax_id": null,
  "line_items": [
    {
      "description": "Widget",
      "quantity": "2",
      "unit_price": "63.50",
      "tax_rate": "5",
      "line_total": "127.00"
    }
  ]
}
```

Rules:

- `version` is required and must equal the current invoice version.
- Only supplied fields change. Supplying `null` clears a nullable field.
- Omitting `line_items` leaves items untouched. Supplying a list replaces **all** items in order;
  the server assigns positions `1..n`. An empty list removes every item.
- Line-item input is not required to be internally consistent; deterministic validation reports
  arithmetic problems after the edit instead of rejecting the business data.
- `reason` is optional, at most 500 characters, and is copied to every field-change row.
- Unknown fields and malformed currencies/dates/decimals return `422`.

## Concurrency and state

The document and invoice rows are locked, then the provided version is compared with the stored
one. A stale version returns:

```json
{
  "error": {
    "code": "version_conflict",
    "message": "The invoice was changed by someone else. Reload and try again.",
    "details": { "current_version": 2, "provided_version": 1 }
  }
}
```

Edits are only allowed while the document is `review_required`. `pending_approval`, `approved`,
`rejected` and other states return `409 invalid_state`. A document without an extracted invoice
returns `409 invoice_not_found`.

Every material change increments `invoices.version` and inserts `field_changes` rows with the
field path, old/new JSON values, actor, reason and timestamp. An edit that changes nothing returns
`200` without incrementing the version or writing history.

Field paths use `vendor_name`, `total`, `invoice_date`, `line_items[1].unit_price` and
`line_items[2]` for added/removed lines. Invalid edits and validation persistence failures roll
back together.

## Revalidation

After a successful edit the API re-runs deterministic validation in the same transaction and
replaces the stored `validation_results`. Clients should fetch
[`/documents/{id}/validation`](VALIDATION.md) after saving.

## Errors

| Code | HTTP | Cause |
|---|---|---|
| `invoice_not_found` | 409 | No extracted invoice for the document |
| `invalid_state` | 409 | Document is not in `review_required` |
| `version_conflict` | 409 | Supplied version is stale |
| `forbidden` | 403 | Role lacks `documents.edit` |
| `not_found` | 404 | Unknown document or no organization membership |
| `unauthenticated` | 401 | Missing or expired session |
| `csrf_failed` | 403 | Missing or mismatched CSRF token |
| `validation_error` | 422 | Invalid payload (unknown field, bad decimal/date/currency) |

## Not implemented yet

- An API to page through `field_changes` (the audit/activity UI arrives later).
- Approval snapshotting and locking after approval (tasks 3.5–3.6).
- Assignment of specific reviewers/approvers.
- Restoring a previous invoice version.
