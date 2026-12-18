# WF-02 Processing Failed — Sandbox

Importable workflow: [`n8n/workflows/WF-02-processing-failed.json`](../../n8n/workflows/WF-02-processing-failed.json).

It receives the signed `document.processing_failed` event emitted when a document reaches a
terminal extraction failure. It verifies authenticity and freshness, deduplicates by event ID,
and posts a sanitized sandbox notification callback. It does not send real email, payments or
customer-facing notifications.

## Flow

```text
Webhook (raw body)
  -> Verify signature and deduplicate (Code)
  -> Valid and new?
       true  -> Post sandbox callback (HTTP)
                 -> Mark processed (Code, increments daily counters)
                 -> Respond success
       false -> Respond rejected / duplicate
```

## Event data

The DocuFlow outbox emits:

```json
{
  "event_type": "document.processing_failed",
  "aggregate": { "type": "document", "id": "<document id>", "version": 2 },
  "data": {
    "document_id": "<document id>",
    "document_version": 2,
    "error_code": "provider_not_configured",
    "execution_id": "<workflow execution id>",
    "integration_id": "<integration id>",
    "attempt": 1
  }
}
```

The workflow sends back:

```json
{
  "execution_id": "…",
  "event_id": "…",
  "integration_id": "…",
  "attempt": 1,
  "status": "succeeded",
  "sandbox": true,
  "simulated_action": "sandbox_processing_failure_notification",
  "summary": {
    "document_id": "…",
    "error_code": "provider_not_configured"
  }
}
```

The dispatcher injects `execution_id`, `integration_id` and `attempt` into the signed envelope
data. The workflow echoes them in the callback, and the API rejects stale attempts.

## Security

Same signature scheme as WF-01:

```text
canonical = "v1." + X-DocuFlow-Timestamp + "." + raw_body
signature = hex(HMAC-SHA256(DOCUFLOW_WEBHOOK_SECRET, canonical))
```

- Raw Body must stay enabled on the Webhook node.
- Timestamps outside ±300 seconds are rejected.
- Event IDs are deduplicated through workflow static data for seven days.
- Only `document.processing_failed` is accepted.
- `DOCUFLOW_WEBHOOK_PREVIOUS_SECRET` is optional and accepted during secret rotation overlap.

## Testing

```bash
node --test n8n/tests/wf-02-verification.test.mjs
```

The tests execute the workflow’s actual verification Code node.
