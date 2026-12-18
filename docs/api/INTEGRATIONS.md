# Integration Configuration API

Task 4.1 adds organization-scoped integration configuration with encrypted secrets. Secrets are
never returned to clients or written to logs.

## Endpoints

| Method | Path | Permission |
|---|---|---|
| GET | `/api/v1/organizations/{organization_id}/integrations` | `integrations.read` |
| GET | `/api/v1/organizations/{organization_id}/integrations/{integration_id}` | `integrations.read` |
| POST | `/api/v1/organizations/{organization_id}/integrations` | `integrations.manage` |
| PATCH | `/api/v1/organizations/{organization_id}/integrations/{integration_id}` | `integrations.manage` |
| POST | `/api/v1/organizations/{organization_id}/integrations/{integration_id}/test` | `integrations.manage` |

Owner and Admin hold both permissions. Reviewer, Approver and Viewer receive `403`.
Cross-organization access returns `404`. CSRF is required for POST/PATCH.

## Create/update

```json
{
  "type": "n8n",
  "name": "Sandbox n8n",
  "webhook_url": "https://n8n.example.com/webhook/…",
  "signing_secret": "a-long-shared-secret"
}
```

- `type` is currently `n8n` only.
- `webhook_url` must be an absolute HTTP(S) URL without embedded credentials. Production requires
  HTTPS and rejects literal private/loopback IP addresses.
- `signing_secret` is 16–200 characters and is encrypted before storage.
- Updating the URL/secret returns the integration to `unverified` and clears the last error.

## Masked response

```json
{
  "id": "…",
  "type": "n8n",
  "name": "Sandbox n8n",
  "status": "unverified",
  "webhook_url_masked": "https://n8n.example.com/webhook/****",
  "signing_secret_masked": "••••••••",
  "signing_secret_set": true,
  "last_tested_at": null,
  "last_test_error": null,
  "created_at": "2026-…",
  "updated_at": "2026-…"
}
```

Secrets and full webhook paths/query strings are never returned. The stored configuration is
AES-GCM ciphertext using `INTEGRATION_ENCRYPTION_KEY` (base64 32-byte key).

## Test connection

`POST …/test` sends a small `integration.test` JSON event to the configured webhook and updates:

- `status` → `active` on a 2xx response, otherwise `error`;
- `last_tested_at`;
- `last_test_error` with a sanitized message (`HTTP 503`, unreachable endpoint).

A successful test makes that integration the only `active` n8n endpoint for the organization; any
other active integrations are set to `disabled` so event dispatch has a single deterministic target.

The probe is signed with the integration's signing secret using the same scheme as business
events (`X-DocuFlow-Timestamp` and `X-DocuFlow-Signature: v1=<hex>`), so one webhook endpoint can
verify every request. It does not include invoice data or document content. It has a short timeout
(`INTEGRATION_TEST_TIMEOUT_SECONDS`, default 10s).

## Errors

| Code | HTTP | Cause |
|---|---|---|
| `encryption_not_configured` | 503 | Missing/invalid encryption key |
| `invalid_webhook_url` | 422 | Bad scheme, credentials, HTTPS/private-address policy |
| `integration_name_conflict` | 409 | Name already used in this organization |
| `integration_config_invalid` | 409 | Stored ciphertext cannot be decrypted |
| `forbidden` | 403 | Role lacks integration permission |
| `not_found` | 404 | Unknown integration or no organization membership |
| `validation_error` | 422 | Invalid body (secret length, unknown field, bad URL format) |

## Not implemented yet

- A separate callback secret.
- API-side key rotation/rewrap and a rotation-overlap workflow for stored integration secrets.
  (The n8n verification workflow does accept an optional previous signing secret during rotation.)
- Audit-log entries for integration changes.
- Multiple concurrent active integrations or per-event routing; a successful connection test
  disables other active integrations.
