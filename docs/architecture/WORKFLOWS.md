# Workflow Executions

`workflow_executions` records the delivery and callback lifecycle independently of document
approval. Approval state never changes because of a callback or automation failure.

## Lifecycle

```text
pending -> dispatched -> running -> succeeded
                                \-> failed
                                \-> timed_out
        \-> retry_scheduled -> dispatched
```

| Status | Set by |
|---|---|
| `pending` | reserved/default before dispatch |
| `dispatched` | outbox dispatcher before HTTP send |
| `running` | dispatcher after a 2xx acceptance |
| `retry_scheduled` | dispatcher after a transient failure |
| `succeeded` / `failed` / `timed_out` | authenticated n8n callback |
| `failed` | dispatcher on terminal config/4xx/exhausted retry |

One execution row exists per outbox event (`outbox_event_id` unique). `attempt` mirrors the outbox
attempt that produced the current state. `started_at` is first dispatch time; `finished_at` is set
for terminal states.

## Callback authentication

Callbacks use HMAC-SHA256 with the integration signing secret over
`v1.<timestamp>.<raw_body>`, with a ±300 second replay window. The callback route is mounted outside
the browser session/CSRF router. See [`../api/CALLBACKS.md`](../api/CALLBACKS.md).

## Isolation

- Callbacks update only the execution row.
- Documents, invoices, approvals and outbox payloads are untouched.
- Response summaries are allowlisted and sanitized before persistence.
- Replayed terminal callbacks are idempotent; conflicting outcomes are rejected.

## Configuration

No new environment variables. Authentication and execution status use the existing integration
signing secret and outbox dispatcher settings.

## Not implemented yet

- Execution listing/detail and retry endpoints (task 4.6).
- Automatic timeout reaper.
- Callback IP allowlists and rate limiting.
- Outbox/execution retention and pruning.
