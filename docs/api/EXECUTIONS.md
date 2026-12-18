# Workflow Execution History API

Task 4.6 exposes workflow execution history and an authorized manual retry.

## Endpoints

| Method | Path | Permission |
|---|---|---|
| GET | `/api/v1/organizations/{organization_id}/automation/executions` | `integrations.read` |
| GET | `/api/v1/organizations/{organization_id}/automation/executions/{execution_id}` | `integrations.read` |
| POST | `/api/v1/organizations/{organization_id}/automation/executions/{execution_id}/retry` | `integrations.manage` |

Owner and Admin hold both permissions. Reviewer, Approver and Viewer receive `403`. Cross-org
access returns `404`.

## List

Query parameters:

| Name | Default | Notes |
|---|---|---|
| `status` | — | `pending`, `dispatched`, `running`, `succeeded`, `failed`, `timed_out`, `retry_scheduled` |
| `integration_id` | — | UUID filter |
| `limit` | 20 | 1–100 |
| `offset` | 0 | ≥ 0 |

Newest first. Response item:

```json
{
  "id": "…",
  "organization_id": "…",
  "outbox_event_id": "…",
  "event_type": "document.approved",
  "document_id": "…",
  "integration_id": "…",
  "integration_name": "Sandbox n8n",
  "external_execution_id": "n8n-exec-1",
  "status": "failed",
  "attempt": 3,
  "response_summary": { "error": "Endpoint returned HTTP 503." },
  "started_at": "…",
  "finished_at": "…",
  "created_at": "…",
  "updated_at": "…"
}
```

`response_summary` is allowlisted and sanitized; it never contains signing secrets or raw document
content.

## Manual retry

`POST …/{execution_id}/retry` is accepted only for `failed` or `timed_out` executions:

- Reuses the **same outbox event ID** and integration;
- sets the outbox event back to `pending`, clears locks/errors and resets the automatic attempt
  budget;
- marks the execution `retry_scheduled`, clears `finished_at` and the external execution ID;
- writes `audit_logs.action = workflow.retry_requested` with actor and previous status;
- returns `202` with the updated execution.

The dispatcher then picks the event up normally (new delivery attempt, same event ID). The
execution's `attempt` counter is monotonic and is not reset by the retry, so callbacks from the
previous delivery are rejected. Retrying an already-queued/running/succeeded execution returns
`409 invalid_state`. Document approval state is never changed by a retry.

## Errors

| Code | HTTP | Cause |
|---|---|---|
| `invalid_state` | 409 | Execution is not failed/timed out |
| `forbidden` | 403 | Role lacks execution permission |
| `not_found` | 404 | Unknown execution or no organization membership |
| `unauthenticated` | 401 | Missing/expired session |
| `csrf_failed` | 403 | Missing/mismatched CSRF |

## Not implemented yet

- Bulk retry or retry with a different integration.
- Automatic timeout reaper creating `timed_out` executions.
- Execution retention/pruning.
