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

One execution row exists per outbox event (`outbox_event_id` unique). `attempt` is a monotonic
outbound-delivery identity: it increments each time the dispatcher prepares an HTTP delivery and is
never reset by a manual retry. `started_at` is first dispatch time; `finished_at` is set for
terminal states.

## Callback authentication

Callbacks use HMAC-SHA256 with the integration signing secret over
`v1.<timestamp>.<raw_body>`, with a ±300 second replay window. The signed envelope data includes
the execution's `attempt`; the callback must echo it. The callback route is mounted outside the
browser session/CSRF router. See [`../api/CALLBACKS.md`](../api/CALLBACKS.md).

## Isolation

- Callbacks update only the execution row.
- Documents, invoices, approvals and outbox payloads are untouched by callbacks.
- Response summaries are allowlisted and sanitized before persistence.
- Replayed terminal callbacks are idempotent; conflicting outcomes are rejected.
- A callback from an older attempt, or any callback while a retry is scheduled, is rejected.

## History and retry

`GET /organizations/{org}/automation/executions` lists executions with pagination and filters;
detail returns one execution. Both require `integrations.read`.

`POST …/{execution_id}/retry` requires `integrations.manage` and is allowed only for `failed` or
`timed_out` executions. It reuses the original outbox event ID, resets the event to `pending` and
records `workflow.retry_requested` in the audit log. The execution becomes `retry_scheduled` and
the dispatcher processes it normally with a new delivery attempt. Callbacks from earlier attempts
cannot finalize the new attempt. Document approval state is never changed.

## Demo organizations

Organizations with `settings_json.demo = true` never open an outbound HTTP request. The dispatcher
records a `succeeded` execution with a `sandbox: true` summary and marks the event `dispatched`.
See [`DEMO_MODE.md`](DEMO_MODE.md).

## Configuration

No new environment variables. Authentication and execution status use the existing integration
signing secret and outbox dispatcher settings.

## Not implemented yet

- Automatic timeout reaper.
- Callback IP allowlists.
- Outbox/execution retention and pruning.
