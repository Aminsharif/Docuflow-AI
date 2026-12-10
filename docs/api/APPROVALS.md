# Approvals Queue API

Task 3.8 adds the queue used by the `/approvals` page. Decisions themselves use the review
endpoints documented in [`REVIEWS.md`](REVIEWS.md).

## Endpoint

| Method | Path | Permission |
|---|---|---|
| GET | `/api/v1/organizations/{organization_id}/approvals` | `documents.decide` |

Owner, Admin and Approver can read the queue. Reviewer and Viewer receive `403`; non-members and
suspended memberships receive `404`.

## Query parameters

| Name | Default | Notes |
|---|---|---|
| `status` | `pending_approval` | `all` (pending/approved/rejected), `pending_approval`, `approved`, `rejected` |
| `q` | — | Case-insensitive search over filename, vendor and invoice number |
| `limit` | 20 | 1–100 |
| `offset` | 0 | ≥ 0 |

Pending documents are ordered oldest-updated first so the queue is worked oldest first. Other
statuses are newest first. Each item joins the normalized invoice.

## Response

```json
{
  "items": [
    {
      "document_id": "…",
      "filename": "invoice.pdf",
      "status": "pending_approval",
      "document_version": 4,
      "vendor_name": "Demo Supplies Ltd",
      "invoice_number": "DEMO-2026-001",
      "currency": "USD",
      "total": "105.00",
      "invoice_version": 1,
      "submitted_at": "2026-12-10T11:00:00Z",
      "created_at": "2026-12-10T10:00:00Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

`submitted_at` uses the document `updated_at`, which is the last status change; there is no
separate submission timestamp column yet.

## Decisions

The queue calls `POST /documents/{id}/approve` or `/reject` with the item's `document_version` and
an optional comment. A stale version returns `409 version_conflict`; the UI surfaces the error and
refreshes the queue.

## Not implemented yet

- Reviewer/approver assignment and personal queues.
- Saved filters or sorting options.
- Separate submission timestamps.
- Bulk decisions.
