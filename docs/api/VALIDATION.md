# Validation API

Task 3.2 persists deterministic validation findings and exposes them for review. Validation never
approves, rejects, edits the invoice or triggers automation.

## Endpoints

| Method | Path | Permission | Status |
|---|---|---|---|
| GET | `/api/v1/documents/{document_id}/validation` | `documents.read` | 200 |
| POST | `/api/v1/documents/{document_id}/revalidate` | `documents.process` | 200 |

All roles may read findings. Owner, Admin, Reviewer and Approver may revalidate; Viewer receives
`403`. Non-members and suspended memberships receive `404` so document existence stays hidden.
CSRF is required for the POST.

## Response

```json
{
  "document_id": "…",
  "invoice_id": "…",
  "invoice_version": 1,
  "findings": [
    {
      "rule_code": "totals.arithmetic_mismatch",
      "severity": "error",
      "message": "Subtotal minus discount plus tax does not match the invoice total within 0.01.",
      "field_path": "total",
      "expected": "105.00",
      "actual": "106.00",
      "rule_version": "1.0",
      "details": {
        "subtotal": "100.00",
        "discount_total": "0.00",
        "tax_total": "5.00",
        "difference": "1.00",
        "tolerance": "0.01"
      }
    }
  ],
  "error_count": 1,
  "warning_count": 0,
  "info_count": 0,
  "has_errors": true
}
```

- Findings are ordered `error`, `warning`, `info`, then rule order, field path and rule code.
- Decimal strings keep at least two fractional digits and drop irrelevant trailing zeros.
- `details` carries rule-specific context and is always an object.
- `invoice_version` is the current normalized invoice version at read time.

## Semantics

- Extraction runs validation immediately after persisting a normalized invoice. Re-extraction
  replaces the previous findings.
- `POST /revalidate` recomputes from the current invoice and replaces all findings atomically.
- `GET` returns the stored findings. Before the first successful run it returns an empty list with
  zero counts (the response is always 200 when an invoice exists).
- A clean invoice produces an empty `findings` list and `has_errors: false`.
- Findings are advisory for the API: they do not change document status. Approval blocking is
  added with the review/approval tasks.
- At most `VALIDATION_MAX_RESULTS` findings are stored (default 500, range 50–5000). Because
  findings are sorted first, errors and warnings survive before informational results.

## Errors

| Code | HTTP | Cause |
|---|---|---|
| `invoice_not_found` | 409 | The document has no extracted invoice yet |
| `forbidden` | 403 | Viewer attempted revalidation |
| `not_found` | 404 | Unknown document or no active organization membership |
| `unauthenticated` | 401 | Missing or expired session |
| `csrf_failed` | 403 | Missing or mismatched CSRF token |
| `validation_error` | 422 | Invalid path parameter |

## Example

```bash
# after login, fetch the CSRF cookie value into $CSRF
curl -b cookies.txt http://localhost:8000/api/v1/documents/$DOC_ID/validation

curl -X POST -b cookies.txt \
  -H "X-CSRF-Token: $CSRF" \
  http://localhost:8000/api/v1/documents/$DOC_ID/revalidate
```

## Not implemented yet

- Validation history; only the latest findings are kept.
- `validated_at` metadata (there is no validation-run header table in Release 1).
- Edit-triggered revalidation and approval gating (tasks 3.3–3.5).
- Pagination separate from the persistence cap.
