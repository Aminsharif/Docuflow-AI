# WF-01 Invoice Approved — Sandbox

Importable workflow: [`n8n/workflows/WF-01-invoice-approved.json`](../../n8n/workflows/WF-01-invoice-approved.json).

It receives the signed `document.approved` / `document.rejected` event from the DocuFlow outbox,
verifies authenticity and freshness, deduplicates by event ID, and posts a sandbox callback. It
does not send email, make payments, create real accounting records or call arbitrary webhooks.

## Flow

```text
Webhook (raw body)
  -> Verify signature and deduplicate (Code)
  -> Valid and new?
       true  -> Post sandbox callback (HTTP)
                 -> Mark processed (Code)
                 -> Respond success
       false -> Respond rejected / duplicate
```

## Signature verification

The workflow mirrors the sender in `app/services/outbox.py`:

```text
canonical = "v1." + X-DocuFlow-Timestamp + "." + raw_body
signature = hex(HMAC-SHA256(DOCUFLOW_WEBHOOK_SECRET, canonical))
```

Checks:

1. `X-DocuFlow-Signature` matches `v1=<64 hex>`.
2. HMAC is compared with `crypto.timingSafeEqual`.
3. Timestamp is within ±300 seconds.
4. JSON parses only after the signature passes.
5. `event_id` is present and `event_type` is approved/rejected.

The Webhook node must keep **Raw Body** enabled. Re-serialising parsed JSON would change bytes and
invalidate the signature.

## Deduplication

The workflow uses n8n workflow static data (`seenEventIds`) and prunes entries older than seven
days. The event is marked processed only **after** the callback succeeds, so a callback failure
allows a retry.

Limitations:

- Static data is per workflow/instance, not distributed.
- Concurrent duplicate executions can race before either marks the ID.
- Production should use a transactional database/Redis dedup claim keyed by `event_id`.

## Sandbox action and callback

The verified event produces a sanitized sandbox result:

```json
{
  "event_id": "…",
  "event_type": "document.approved",
  "status": "succeeded",
  "sandbox": true,
  "simulated_action": "sandbox_invoice_record",
  "processed_at": "…",
  "summary": {
    "invoice_number": "DEMO-2026-001",
    "vendor_name": "Demo Supplies Ltd",
    "currency": "USD",
    "total": "105.00",
    "decision": "approved"
  }
}
```

It posts this JSON to `DOCUFLOW_CALLBACK_URL` with
`X-DocuFlow-Callback-Token: DOCUFLOW_CALLBACK_TOKEN`. The callback endpoint and execution state
machine are task 4.5; until that exists, keep the HTTP node disabled or expect a failed execution.
The callback payload never contains the original file, signing secret or raw AI output.

## Responses

| Condition | HTTP |
|---|---|
| Valid new event, callback succeeded | 200 |
| Duplicate event ID | 200 with `duplicate: true` |
| Missing/invalid signature or stale timestamp | 401 |
| Invalid JSON, missing event ID or unsupported event type | 400 |
| Missing workflow signing secret | 500 |

## Testing

```bash
node --test n8n/tests/wf-01-verification.test.mjs
```

The harness runs the workflow's actual Code-node JavaScript against:

- valid signature and sandbox result;
- invalid signature;
- stale timestamp;
- unsupported event type;
- duplicate event ID after marking processed;
- missing signing secret.

No live n8n instance is required for these tests.

## Not implemented yet

- Authenticated callback endpoint and execution state (task 4.5).
- Distributed replay protection (database/Redis).
- Real demo spreadsheet integration; the callback is the sandbox result.
- Secret rotation overlap handling.
- Workflow export automation from n8n into this repository.
