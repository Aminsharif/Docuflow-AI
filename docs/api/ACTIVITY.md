# Activity / Audit API

Task 3.8 adds the audit timeline used by the `/activity` page. Entries are written by review
actions; see [`../architecture/OUTBOX.md`](../architecture/OUTBOX.md).

## Endpoint

| Method | Path | Permission |
|---|---|---|
| GET | `/api/v1/organizations/{organization_id}/audit-logs` | `audit.read` |

Owner, Admin, Reviewer and Approver can read the timeline. Viewer receives `403`; non-members and
suspended memberships receive `404`.

## Query parameters

| Name | Default | Notes |
|---|---|---|
| `action` | — | Exact action, e.g. `document.approved` |
| `resource_type` | — | Exact resource type, e.g. `document` |
| `resource_id` | — | UUID filter |
| `actor_id` | — | UUID filter |
| `limit` | 50 | 1–100 |
| `offset` | 0 | ≥ 0 |

Entries are ordered newest first.

## Response

```json
{
  "items": [
    {
      "id": "…",
      "actor_type": "user",
      "actor_id": "…",
      "actor_name": "Approver",
      "actor_email": "approver@example.com",
      "action": "document.approved",
      "resource_type": "document",
      "resource_id": "…",
      "metadata": {
        "decision": "approved",
        "invoice_version": 1,
        "comment": "Checked against the source"
      },
      "request_id": "…",
      "created_at": "2026-12-10T11:00:00Z"
    }
  ],
  "total": 1,
  "limit": 50,
  "offset": 0
}
```

Actor name/email come from a left join on `users`; deleted actors remain visible as `null` with the
stored `actor_id`. The UI links document resources back to the detail page.

## Current event coverage

| Action | Written by |
|---|---|
| `document.submitted_for_approval` | Submit |
| `document.approved` | Approve |
| `document.rejected` | Reject |

Invoice field edits are recorded in `field_changes`, not `audit_logs`; they do not appear in this
timeline yet.

## Not implemented yet

- Free-text search across actor, action and metadata.
- Export, retention controls or a full event catalogue.
- Audit entries for document reads/downloads, authentication events, invitations, membership
  changes and integration changes.
