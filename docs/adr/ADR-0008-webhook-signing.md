# ADR-0008 — Webhook signing, replay protection and idempotency

- **Status:** Proposed
- **Date:** 2026-12-09
- **Related:** Master plan §11.3, §6.2; product rule 7

## Context

Approved invoices trigger external n8n workflows. Delivery can be retried and n8n can receive
duplicates. Attackers could replay or forge requests. n8n must be able to verify authenticity
without sharing user credentials.

## Decision

Canonical request:

- Method `POST`, JSON body, exact bytes signed as sent.
- Headers:
  - `X-DocuFlow-Event-Id: <uuid>`
  - `X-DocuFlow-Event-Type: invoice.approved`
  - `X-DocuFlow-Timestamp: <unix seconds>`
  - `X-DocuFlow-Signature: v1=<hex hmac>`
  - `X-DocuFlow-Trace-Id: <uuid>`
- Signature input: `v1.<timestamp>.<raw_body>` using HMAC-SHA256 with the integration secret.
- Receiver verifies with constant-time comparison and rejects timestamps outside ±300 s
  (configurable).
- Receiver persists `event_id` and rejects duplicates (idempotent side effects keyed by it).
- Secrets are encrypted at rest; rotation supports an overlap window (two active secrets).
- Callbacks from n8n use a **separate** authenticated mechanism (per-integration callback token
  or HMAC secret); public webhook URLs are not reused for callbacks.
- Sanitized delivery attempts (status, error class, timestamp) are persisted; response bodies are
  truncated and never contain secrets.

## Alternatives considered

1. **Unsigned webhook with shared bearer token** — simpler, but no body integrity and weaker
   replay story.
2. **Asymmetric signatures (Ed25519)** — strong, but key distribution inside n8n adds friction
   for the showcase; HMAC with rotation is sufficient here.
3. **mTLS** — operationally heavy for the target deployment.

## Consequences

- n8n must read the raw body before parsing for verification; documented in the workflow.
- Clock skew between services must be monitored; NTP assumed.
- Replay cache/dedup table grows; retention is bounded and documented.
- Stable event IDs make manual retries safe.

## Open questions

- Exact header names once the n8n workflow is built (kept stable by this ADR).
- Callback authentication style (recommended: per-integration HMAC with a distinct secret).
- Replay window (start: 300 s).
