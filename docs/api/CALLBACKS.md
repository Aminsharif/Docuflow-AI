# n8n Callback API

Task 4.5 adds an authenticated callback endpoint and workflow execution state. The endpoint is
**not** a browser route: it does not use the session cookie or CSRF dependency.

## Endpoint

```
POST /api/v1/automation/callbacks/n8n
```

Authentication is HMAC-SHA256 using the integration signing secret:

| Header | Value |
|---|---|
| `X-DocuFlow-Callback-Timestamp` | Unix seconds |
| `X-DocuFlow-Callback-Signature` | `v1=<hex HMAC>` |

Canonical string: `v1.<timestamp>.<raw_body>`. The timestamp must be within ±300 seconds.
Missing/invalid credentials return `401 callback_auth_failed`.

## Payload

```json
{
  "execution_id": "…",
  "event_id": "…",
  "integration_id": "…",
  "status": "succeeded",
  "external_execution_id": "n8n-exec-1",
  "summary": {
    "message": "sandbox workflow completed",
    "invoice_number": "DEMO-2026-001"
  }
}
```

- `status` is `running`, `succeeded`, `failed` or `timed_out`.
- IDs must match the stored execution, event and integration; otherwise `404`.
- `summary` is allowlisted and string values are truncated; unknown keys are dropped.
- The callback updates **only** `workflow_executions`. It cannot change document approval,
  invoices, outbox payloads or integration configuration.

## Execution states

```text
pending -> dispatched -> running -> succeeded
                                \-> failed
                                \-> timed_out
        \-> retry_scheduled -> dispatched
```

The dispatcher creates/updates the execution when it sends an event. A 2xx delivery moves it to
`running`; transient failures move it to `retry_scheduled`; terminal delivery failures move it to
`failed`. Callbacks finalise the state.

## Replay and conflicts

- Replaying the same terminal status returns `200` with the existing outcome and writes nothing.
- A different terminal status returns `409 execution_conflict`.
- A `running` callback after `retry_scheduled` returns `409`.
- Unknown execution/event/integration combinations return `404`.

## Errors

| Code | HTTP | Cause |
|---|---|---|
| `callback_auth_failed` | 401 | Missing/invalid signature, stale timestamp, unknown integration, unreadable secret |
| `execution_not_found` | 404 | Unknown or mismatched execution |
| `execution_conflict` | 409 | Conflicting terminal/replayed transition |
| `invalid_callback` | 422 | Invalid JSON, body shape or status |

## Not implemented yet

- Execution history read API and manual retry (task 4.6).
- Automatic `timed_out` reaper for executions that never callback.
- Callback rate limiting and IP allowlists.
- Distributed n8n-side deduplication (workflow static data is used for the sandbox).
