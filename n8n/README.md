# n8n Sandbox Workflows

Importable workflows for the DocuFlow n8n sandbox. They are **not** installed or activated
automatically, and they must never perform real email, payment, accounting or customer actions.

| Workflow | File | Purpose |
|---|---|---|
| WF-01 Invoice approved | [`workflows/WF-01-invoice-approved.json`](workflows/WF-01-invoice-approved.json) | Verify a signed approval/rejection event, deduplicate it and return an authenticated sandbox callback |
| WF-02 Processing failed | [`workflows/WF-02-processing-failed.json`](workflows/WF-02-processing-failed.json) | Verify a signed processing-failure event and return a sandbox notification callback |
| WF-03 Daily summary | [`workflows/WF-03-daily-summary.json`](workflows/WF-03-daily-summary.json) | Scheduled sandbox summary from workflow-local counters |
| WF-04 Demo cleanup | [`workflows/WF-04-demo-cleanup.json`](workflows/WF-04-demo-cleanup.json) | Scheduled call to the token-authenticated demo cleanup endpoint |

Detailed runbooks:

- [`docs/n8n/WF-01-INVOICE-APPROVED.md`](../docs/n8n/WF-01-INVOICE-APPROVED.md)
- [`docs/n8n/WF-02-PROCESSING-FAILED.md`](../docs/n8n/WF-02-PROCESSING-FAILED.md)
- [`docs/n8n/WF-03-DAILY-SUMMARY.md`](../docs/n8n/WF-03-DAILY-SUMMARY.md)
- [`docs/n8n/WF-04-DEMO-CLEANUP.md`](../docs/n8n/WF-04-DEMO-CLEANUP.md)

## Import

1. Open the n8n workflow editor.
2. **Workflows → Import from File** and select the JSON file.
3. Keep the workflow inactive until the environment variables and callback endpoint are ready.
4. Copy the production webhook URL into a DocuFlow integration (`status` must be `active`).
5. Activate the workflow.

## Required n8n configuration

| Variable | Purpose |
|---|---|
| `DOCUFLOW_WEBHOOK_SECRET` | Must equal the integration signing secret; used for both event verification and callback signing |
| `DOCUFLOW_WEBHOOK_PREVIOUS_SECRET` | Optional; accepted for verification during a rotation overlap window. Callbacks are always signed with the current secret |
| `DOCUFLOW_CALLBACK_URL` | DocuFlow callback endpoint, e.g. `https://api.example.com/api/v1/automation/callbacks/n8n` |
| `DOCUFLOW_MAINTENANCE_URL` | Full demo-cleanup endpoint for WF-04, e.g. `https://api.example.com/api/v1/automation/maintenance/demo-cleanup` |
| `DOCUFLOW_MAINTENANCE_TOKEN` | Must equal the API `MAINTENANCE_TOKEN`; used only by WF-04 |

The Code node needs:

```text
N8N_BLOCK_ENV_ACCESS_IN_NODE=false
NODE_FUNCTION_ALLOW_BUILTIN=crypto
```

These values belong in the n8n process or task-runner environment. Do not put secrets in the
workflow JSON, exported files, screenshots or documentation.

## Event routing note

DocuFlow currently dispatches to one active n8n integration URL. If WF-01 and WF-02 are both
needed at the same time, point that integration at an n8n router/Switch workflow that forwards
by `event_type`, or deploy the event-specific workflow for the selected integration. A single
WF-01 webhook rejects `document.processing_failed` by design.

## Verify the workflow logic

```bash
node --test n8n/tests/wf-01-verification.test.mjs
node --test n8n/tests/wf-02-verification.test.mjs
node --test n8n/tests/workflows-structure.test.mjs
```

The WF-01/WF-02 harnesses execute the actual verification Code nodes. The structure test checks
that every importable workflow has valid node references and no embedded secrets.
