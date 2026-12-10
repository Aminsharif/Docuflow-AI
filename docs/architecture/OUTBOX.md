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

Outbox only decisions create events. The dispatcher (`OutboxDispatcher`, task 4.2) claims due
`pending` events with `SELECT … FOR UPDATE SKIP LOCKED`, marks them `dispatching`, increments
`attempts`, and sends a stable JSON envelope to the oldest active n8n integration:

```json
{
  "event_id": "…",
  "event_type": "document.approved",
  "occurred_at": "2026-12-10T11:00:00+00:00",
  "organization_id": "…",
  "aggregate": { "type": "document", "id": "…", "version": 5 },
  "data": {
    "document_id": "…",
    "document_version": 5,
    "invoice_version": 1,
    "decision": "approved",
    "actor_user_id": "…",
    "comment": "…",
    "invoice_number": "DEMO-2026-001",
    "vendor_name": "Demo Supplies Ltd",
    "currency": "USD",
    "total": "105.00",
    "invoice_date": "2026-12-01",
    "due_date": "2026-12-31"
  },
  "trace_id": "…"
}
```

`data` is an explicit allowlist; unexpected payload keys are dropped. Decimals are strings, dates
are ISO-8601, and the original file is never sent. A successful 2xx marks the event `dispatched`;
missing integration, HTTP errors and network errors mark it `failed` with a sanitized message.
Attempts and lock fields are persisted.

Status lifecycle (task 4.2):

```text
pending -> dispatching -> dispatched
                      \-> failed
```

Retries, backoff, 4xx/5xx classification, HMAC signing and replay protection are task 4.3.
Events are not dispatched without an `active` n8n integration.

## Concurrency

Approve/reject uses the same document row lock and expected-version check as the rest of the
review workflow. Two approvers racing on the same version produce exactly one decision and one
outbox event; the other request receives `409`. This is covered by
`tests/test_approval_concurrency.py`.

Submit and decisions keep `workflow_executions` untouched; automation state is separate and not
created here.

## Not implemented yet

- HMAC-signed webhook delivery, replay protection and retry policy (task 4.3).
- Lease reclaim for events stuck in `dispatching` after a crash (task 4.3).
- n8n sandbox workflow and authenticated callbacks (tasks 4.4–4.5).
- Execution history API/UI (task 4.6).
- Retention/pruning for old outbox events and audit rows.
