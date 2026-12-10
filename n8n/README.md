# n8n Sandbox Workflows

Importable workflows for the DocuFlow n8n sandbox. They are **not** installed or activated
automatically, and they must never perform real email, payment, accounting or customer actions.

| Workflow | File | Purpose |
|---|---|---|
| WF-01 Invoice approved | [`workflows/WF-01-invoice-approved.json`](workflows/WF-01-invoice-approved.json) | Verify a signed approval event, deduplicate it and return an authenticated sandbox callback |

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
| `DOCUFLOW_CALLBACK_URL` | DocuFlow callback endpoint, e.g. `https://api.example.com/api/v1/automation/callbacks/n8n` |

The Code node needs:

```text
N8N_BLOCK_ENV_ACCESS_IN_NODE=false
NODE_FUNCTION_ALLOW_BUILTIN=crypto
```

These values belong in the n8n process or task-runner environment. Do not put secrets in the
workflow JSON, exported files, screenshots or documentation.

## Verify the workflow logic

```bash
node --test n8n/tests/wf-01-verification.test.mjs
```

The test harness executes the workflow's verification and deduplication Code nodes directly.
