# Integrations and Secret Storage

Task 4.1 stores organization integrations and their webhook credentials. It does not dispatch
events yet; delivery, signing and retries arrive in tasks 4.2–4.3.

## Model

`integrations` belongs to one organization and has a unique `(organization_id, name)` pair.
Supported type: `n8n`. Statuses: `unverified`, `active`, `error`, `disabled`.

The configuration column `encrypted_config_reference` stores AES-GCM ciphertext, not a reference
to an external vault. The plaintext JSON contains:

```json
{ "webhook_url": "https://…", "signing_secret": "…" }
```

## Encryption

- Key: `INTEGRATION_ENCRYPTION_KEY`, base64-encoded 32 bytes.
- Cipher: AES-256-GCM with a random 12-byte nonce and authenticated associated data.
- Format: URL-safe base64 of `nonce || ciphertext || tag`.
- The key is read from the environment only; never stored in PostgreSQL or returned by APIs.
- Missing/invalid key returns `503 encryption_not_configured` for configuration operations.
- Changing the key makes existing ciphertext unreadable; key rotation/rewrap is a future task.

Generate a development key:

```bash
python -c "import base64,os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
```

Never commit the generated value.

## Read masking

List/detail responses expose a masked webhook path (`/webhook/****`), a fixed secret indicator and
`signing_secret_set`. The full URL, query string and secret never leave the API. Decryption
failures degrade the mask to `unavailable` instead of leaking ciphertext.

## Test connection

The explicit test action sends:

```json
{
  "event_type": "integration.test",
  "integration_id": "…",
  "message": "DocuFlow connection test"
}
```

signed with `X-DocuFlow-Timestamp` and `X-DocuFlow-Signature: v1=<hex>` using the integration's
signing secret. It does not include document data.

Production URL validation requires HTTPS and rejects literal private/loopback IPs; hostname DNS
rebinding is not fully mitigated yet. HTTP and loopback URLs are allowed outside production for local n8n
testing. HTTP client request logging is suppressed so webhook paths do not appear in logs.

## Permissions

`integrations.read` and `integrations.manage` are granted to Owner and Admin only. Test/create/
update require manage. All queries are scoped by the organization in the path.

## Configuration

| Variable | Default | Notes |
|---|---|---|
| `INTEGRATION_ENCRYPTION_KEY` | — | Base64 32-byte AES key; required to configure integrations |
| `INTEGRATION_TEST_TIMEOUT_SECONDS` | 10 | Test webhook timeout (0–60) |

## Not implemented yet

- Key rotation/rewrap and a rotation-overlap workflow in the API; the n8n verification workflow
  accepts an optional previous signing secret during rotation.
- Non-n8n integration types.
- Audit log entries for integration changes.
- Multiple concurrent active integrations or per-event routing.
