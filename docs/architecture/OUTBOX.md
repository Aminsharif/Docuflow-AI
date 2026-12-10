# Audit Log and Outbox

Task 3.6 makes the approval decision atomic with its audit trail and outbox event. Dispatch and
signed delivery are Phase 4 tasks; nothing leaves the database yet.

## Decision transaction

Approve and reject write all of the following before one commit:

1. `documents.status` and incremented `documents.version`;
2. an `approvals` row with decision, actor, comment and `invoice_version`;
3. an `audit_logs` row with actor, action, resource, request id and metadata;
4. a `pending` `outbox_events` row;
5. an optional `idempotency_keys` replay record.

If any insert or the commit fails, the whole transaction rolls back: the document stays in
`pending_approval` (or `review_required`) and no approval, audit, outbox or idempotency row
survives.

Submit writes the status change and an audit row only. Replayed idempotent requests return the
stored response and write no new rows.

## Audit entries

| Field | Example |
|---|---|
| `actor_type` | `user` |
| `actor_id` | deciding user |
| `action` | `document.approved` |
| `resource_type` | `document` |
| `resource_id` | document id |
| `metadata_json` | decision, invoice version, comment, target status |
| `request_id` | API request correlation id |

Actions: `document.submitted_for_approval`, `document.approved`, `document.rejected`.

## Outbox events

Only decisions create events.

```json
{
  "event_type": "document.approved",
  "aggregate_type": "document",
  "aggregate_id": "…",
  "payload_json": {
    "document_id": "…",
    "document_version": 5,
    "invoice_version": 3,
    "decision": "approved",
    "actor_user_id": "…",
    "comment": "Checked against the source PDF"
  },
  "status": "pending",
  "attempts": 0
}
```

`event_type` is `document.approved` or `document.rejected`.

Status lifecycle (dispatch in Phase 4):

```text
pending -> dispatched
   |
   +-> failed (dispatch error; retry policy to be added)
```

Rows are claimed in `(status, available_at)` order. The payload deliberately references the
invoice version rather than copying every field; invoice edits are frozen after submission so the
approved version is stable.

## Concurrency

Approve/reject uses the same document row lock and expected-version check as the rest of the
review workflow. Two approvers racing on the same version produce exactly one decision and one
outbox event; the other request receives `409`. This is covered by
`tests/test_approval_concurrency.py`.

Submit and decisions keep `workflow_executions` untouched; automation state is separate and not
created here.

## Not implemented yet

- Outbox dispatcher with `SKIP LOCKED`, retries and backoff (Phase 4).
- HMAC-signed webhook delivery and replay protection (Phase 4).
- Audit read API and activity UI (task 3.8).
- Retention/pruning for expired idempotency keys and old audit rows.
