# WF-04 Demo Cleanup — Sandbox

Importable workflow: [`n8n/workflows/WF-04-demo-cleanup.json`](../../n8n/workflows/WF-04-demo-cleanup.json).

An hourly scheduled workflow that calls the token-authenticated DocuFlow maintenance endpoint.
That endpoint expires demo sessions and deletes their isolated organizations, users, documents
and stored objects using the existing demo cleanup service.

## Flow

```text
Hourly schedule
  -> POST /api/v1/automation/maintenance/demo-cleanup
       header: X-Maintenance-Token
```

## Required n8n variables

| Variable | Purpose |
|---|---|
| `DOCUFLOW_MAINTENANCE_URL` | Full URL, for example `https://api.example.com/api/v1/automation/maintenance/demo-cleanup` |
| `DOCUFLOW_MAINTENANCE_TOKEN` | Must equal the API `MAINTENANCE_TOKEN`; never commit the value |

The API returns:

```json
{ "cleaned": 2 }
```

If `MAINTENANCE_TOKEN` is not configured on the API, the endpoint returns `503 maintenance_disabled`.
A missing or wrong header returns `401 unauthorized`.

## Safety

- The endpoint is mounted outside browser-session and CSRF handling, like the n8n callback route.
- It performs the same cleanup as the worker loop (`DemoService.cleanup_expired`).
- It only deletes organizations flagged as demo and their isolated users/documents.
- It does not run against production data unless that environment is explicitly configured.

## Testing

Workflow structure is covered by `n8n/tests/workflows-structure.test.mjs`. The API endpoint is
covered by backend tests in `apps/api/tests/test_maintenance.py`.
