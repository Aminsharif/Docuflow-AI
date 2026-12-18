# Data Retention and Deletion

- **Status:** Release 1 policy implemented
- **Date:** 2026-12-11
- **Task:** Phase 5.8
- **Related:** `docs/security/PRIVACY_NOTICE.md`, ADR-0010, master plan §14

This document describes the implemented Release 1 policy. It is not a legal opinion or a claim of
regulatory compliance.

## Retention by data type

| Data | Default retention | Deletion behaviour |
|---|---|---|
| Original uploaded document/object | Until an Owner/Admin deletes it; demo documents expire with the session | Tombstone commits first; a retryable cleanup job removes the object and finalizes rows |
| Extracted invoice, line items, validation findings | Same as the parent document | Cascades with the document |
| Field-change history, approvals | Same as the parent document | Cascades with the document |
| Document jobs | Same as the parent document | Extraction jobs are cancelled or deleted; the durable `delete_document` job is retained as cleanup history |
| Outbox events and workflow executions | Same as the parent document when the event belongs to that document | Deleted with the document; workflow rows cascade from the outbox event |
| Idempotency keys | Until expiry or document deletion | Keys referencing the deleted document are removed |
| Audit logs | No automatic purge in Release 1 | Retained for accountability; a `document.deleted` entry is written without file contents |
| Sessions | `SESSION_TTL_MINUTES` (default 720) or logout/logout-all | Revoked/expired |
| Rate-limit counters | Window expiry; manual prune available | Keys are SHA-256 hashes, not raw emails/IPs |
| Demo sessions/documents | 60 minutes by default | Worker cleanup removes database rows and stored objects |
| Encrypted integration secrets | Until integration deletion | Requires the integration configuration to be removed; key rotation is future work |
| Backups | Phase 6 policy | Not implemented yet |

## Automatic document retention

`DOCUMENT_RETENTION_DAYS` defaults to `0`, meaning documents are kept until an authorized user
deletes them. Setting it to a positive number enables the worker retention loop:

- documents older than the cutoff are selected in bounded batches;
- each eligible document follows the same two-phase deletion service as the API, in its own
  transaction;
- a document that is processing or has in-flight automation is skipped and retried on the next
  interval;
- the audit entry records `reason: retention`;
- object or database cleanup failures are retried by the cleanup job with backoff;
- `RETENTION_CLEANUP_INTERVAL_SECONDS` controls the interval (default 3600).

This is an age-based policy, not a legal-hold system. Do not enable it where records must be retained
for statutory or contractual reasons.

## User-initiated deletion

```http
DELETE /api/v1/documents/{document_id}
```

- Requires an authenticated Owner or Admin (`documents.delete`).
- Requires CSRF.
- Cross-tenant callers receive `404`.
- Commits a `deleting` tombstone and a `delete_document` cleanup job, then lets the worker remove the
  stored object, document jobs, outbox/workflow rows, idempotency keys and the document row
  (cascading invoices, validation, approvals and field changes).
- Writes an audit entry `document.deleted`.
- Returns `202`.

### Ordering and failure handling

1. In one transaction, lock the document, reject running extraction or in-flight automation,
   cancel pending extraction jobs and queued outbox/workflow attempts, commit the `deleting`
   tombstone and enqueue the durable cleanup job.
2. The cleanup job deletes the object only after that commit succeeds.
3. The cleanup job deletes dependent operational rows, writes the audit entry and removes the
   document row in a second transaction.

If object deletion fails, the tombstone remains and the cleanup job retries; no live document row
is left pointing at a missing object. A database failure after object deletion also leaves the
tombstone and job in place for retry. Documents in `deleting` are hidden from reads and cannot be
processed or reviewed.

## Organization/account deletion

Not implemented in Release 1. An organization owner must use support/operations for a full tenant
erasure request. This is a documented gap for a commercial deployment.

## Audit and backups

Audit records are retained after document deletion to preserve accountability. They must not contain
document contents; review actions may contain decision comments. Backups and restore drills are
Phase 6 work and must follow the same retention policy.

## Limitations

- No automatic audit-log or outbox/execution pruning yet.
- No organization/account self-service deletion.
- No legal-hold or jurisdictional retention overrides.
- Object deletion is not transactional with PostgreSQL.
- Backups and object-storage lifecycle rules are not implemented.
- Rate-limit counters are pruned manually, not by the worker.
