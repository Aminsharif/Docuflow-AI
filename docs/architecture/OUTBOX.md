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
    "due_date": "2026-12-31",
    "execution_id": "…",
    "integration_id": "…",
    "attempt": 2
  },
  "trace_id": "…"
}
```

`data` is an explicit allowlist; unexpected payload keys are dropped. The dispatcher injects
`execution_id`, `integration_id` and the monotonic delivery `attempt`. Decimals are strings, dates
are ISO-8601, and the original file is never sent.

## Signing

Each delivery signs the exact body bytes and timestamp with the integration secret:

```text
canonical = "v1." + timestamp + "." + raw_json_body
signature = hex(HMAC-SHA256(secret, canonical))
```

Headers:

| Header | Value |
|---|---|
| `X-DocuFlow-Event-Id` | outbox event id |
| `X-DocuFlow-Event-Type` | `document.approved` / `document.rejected` |
| `X-DocuFlow-Timestamp` | Unix seconds |
| `X-DocuFlow-Signature` | `v1=<hex>` |
| `X-DocuFlow-Trace-Id` | same as event id |
| `Content-Type` | `application/json` |

The n8n workflow must verify the signature with a constant-time comparison and reject timestamps
outside ±300 seconds (task 4.4). The sender never logs the secret or full webhook URL.

## Retry policy

| Outcome | Result |
|---|---|
| 2xx | `dispatched` |
| 408, 425, 429, 5xx, timeout/network error | retryable |
| other 4xx / 3xx | terminal `failed` |
| missing integration / unreadable config | terminal `failed` |

Retries use exponential backoff with jitter:

```text
delay = min(outbox_retry_max_seconds,
            outbox_retry_base_seconds * 2^(attempt-1)) * (0.5 + 0.5 * random())
```

`attempts` increments per claim. When attempts reach `OUTBOX_MAX_ATTEMPTS`, the event becomes
`dead_letter` with `Retries exhausted: …`. Stale `dispatching` claims older than
`OUTBOX_LEASE_SECONDS` are reclaimed to `pending`; exhausted stale claims become `dead_letter`.

Status lifecycle:

```text
pending -> dispatching -> dispatched
                     \-> pending (retry)
                     \-> failed (terminal 4xx/config)
                     \-> dead_letter (retries exhausted)
```

Events are not dispatched without an `active` n8n integration.

The dispatcher also creates/updates one `workflow_executions` row per event (`dispatched` before
send, `running` after 2xx, `retry_scheduled` on transient failure). The authenticated n8n callback
records `running` or a terminal outcome without changing document approval, and must echo the
current delivery attempt. See
[`WORKFLOWS.md`](WORKFLOWS.md).

## Concurrency

Approve/reject uses the same document row lock and expected-version check as the rest of the
review workflow. Two approvers racing on the same version produce exactly one decision and one
outbox event; the other request receives `409`. This is covered by
`tests/test_approval_concurrency.py`.

Submit and decisions keep `workflow_executions` untouched; automation state is separate and not
created here.

## Not implemented yet

- API-side signing-secret rotation; the n8n verification workflow accepts an optional previous
  secret during rotation.
- Retention/pruning for old outbox events and audit rows.
