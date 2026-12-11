# WF-03 Daily Summary — Sandbox

Importable workflow: [`n8n/workflows/WF-03-daily-summary.json`](../../n8n/workflows/WF-03-daily-summary.json).

A scheduled workflow that creates a **sandbox-only** daily summary from the workflow-local
counters maintained by WF-01/WF-02. It does not query customer data or send external messages.

## Flow

```text
Daily schedule (06:00)
  -> Build daily summary (Code)
  -> Sandbox summary complete (NoOp)
```

## Counters

WF-01 and WF-02 increment workflow static data after a successful callback:

```json
{
  "dailyCounters": {
    "2026-12-11": { "approved": 1, "rejected": 0, "failed": 1, "total": 2 }
  }
}
```

WF-03 emits:

```json
{
  "date": "2026-12-11",
  "counters": { "approved": 1, "rejected": 0, "failed": 1, "total": 2 },
  "sandbox": true,
  "simulated_action": "sandbox_daily_summary",
  "generated_at": "…"
}
```

## Limitations

- Counters are per n8n instance and workflow static data, not a distributed usage store.
- Usage metering in DocuFlow is still a separate recovery task (R3.1). This workflow must not be
  presented as billing or production analytics.
- The schedule node is inactive until imported and explicitly activated.
- DocuFlow dispatches to one active integration URL; use a router workflow if WF-01 and WF-02
  must run from the same integration.

## Testing

Workflow structure is covered by `n8n/tests/workflows-structure.test.mjs`. No live n8n instance
is required.
