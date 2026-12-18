# Invoice Upload API

Phase 2.2 adds the secure upload endpoint. It validates the file before anything is stored,
writes the original to private object storage, creates a `documents` row and enqueues an
`extract_invoice` job in the same transaction. The document starts in `queued` when the job queue
is available (otherwise `uploaded` until it is queued explicitly).

## Endpoint

| Method | Path | Permission |
|---|---|---|
| POST | `/api/v1/organizations/{organization_id}/documents` | `documents.upload` |

Multipart form field: `file` (required). CSRF header required. Request body size is bounded by
the API and the configured limit.

### Roles

| Role | Upload |
|---|---|
| Owner, Admin, Reviewer, Approver | Yes |
| Viewer | No (403) |
| Non-member | 404 (existence hidden) |

### Example

```bash
# 1. obtain CSRF cookie/token (after login)
curl -c cookies.txt -b cookies.txt http://localhost:8000/api/v1/auth/csrf

# 2. upload (replace CSRF with the docuflow_csrf cookie value)
curl -b cookies.txt \
  -H "X-CSRF-Token: $CSRF" \
  -F "file=@invoice.pdf;type=application/pdf" \
  http://localhost:8000/api/v1/organizations/$ORG_ID/documents
```

### Response (201)

```json
{
  "id": "…",
  "organization_id": "…",
  "filename": "invoice.pdf",
  "mime_type": "application/pdf",
  "size_bytes": 48213,
  "checksum": "…64 hex…",
  "page_count": 2,
  "status": "queued",
  "version": 1,
  "created_at": "2026-12-10T…Z"
}
```

`storage_key` is never returned.

## Read endpoints

| Method | Path | Permission |
|---|---|---|
| GET | `/api/v1/organizations/{organization_id}/documents` | `documents.read` |
| GET | `/api/v1/documents/{document_id}` | `documents.read` |
| GET | `/api/v1/documents/{document_id}/extractions` | `documents.read` |
| POST | `/api/v1/documents/{document_id}/download-url` | `documents.read` |
| GET | `/api/v1/documents/{document_id}/content` | `documents.read` |

All roles (Owner, Admin, Reviewer, Approver, Viewer) can read and download. Non-members and
suspended memberships receive `404`; the API does not confirm that a document exists.

### List

Query parameters:

| Name | Default | Notes |
|---|---|---|
| `limit` | 20 | 1–100 |
| `offset` | 0 | ≥ 0 |
| `status` | — | One of the document lifecycle states; invalid values return 422 |

Items are ordered newest first. Response:

```json
{ "items": [ … ], "total": 42, "limit": 20, "offset": 0 }
```

### Detail

`GET /documents/{id}` returns the same fields as the upload response. Cross-organization access is
hidden with `404`.

## Deletion

| Method | Path | Permission |
|---|---|---|
| DELETE | `/api/v1/documents/{document_id}` | `documents.delete` |

Only Owner and Admin roles hold `documents.delete`. The request requires CSRF. Deletion removes the
stored object, document jobs, outbox/workflow rows, idempotency keys and the document row
(cascading invoices, validation, approvals and field changes), then writes a `document.deleted`
audit entry.

The request is two-phase:

1. It locks the document, rejects deletion while extraction is running or an automation delivery or
   workflow execution is in flight (`409 document_busy`), cancels pending extraction jobs and
   queued outbox/workflow attempts, and commits a `deleting` tombstone plus a durable
   `delete_document` cleanup job.
2. The cleanup job removes the stored object only after the tombstone commits, then removes the
   database rows and writes the audit entry. Storage or database failures are retried with backoff.

The endpoint returns `202` once the tombstone and cleanup job commit. Documents in `deleting` are
hidden from list and detail reads and cannot be processed or reviewed. Cross-tenant and non-member
callers receive `404`; Reviewers, Approvers and Viewers receive `403`. See
[`../security/RETENTION.md`](../security/RETENTION.md).

## Processing endpoints

Task 2.8 wires extraction into the durable job queue. Uploads enqueue automatically; these
endpoints exist for explicit (re)queueing and retries.

| Method | Path | Permission | Accepted states |
|---|---|---|---|
| POST | `/api/v1/documents/{document_id}/process` | `documents.process` | `uploaded` |
| POST | `/api/v1/documents/{document_id}/retry` | `documents.process` | `failed` |

Both return `202 Accepted` with the document in `queued`, and enqueue an `extract_invoice` job in
the same transaction. The document row is locked and an existing active extraction job is reused
instead of inserting a duplicate. The status change and job insert are atomic; a failure leaves the
document unchanged.

Owner, Admin, Reviewer and Approver roles hold `documents.process`; Viewers receive `403`.
Non-members receive `404`. A request from any other document state returns
`409 invalid_transition`. If the queue is not configured the API returns
`503 queue_unavailable`.

The worker claims the job, moves the document `queued -> processing`, extracts text (embedded PDF
text or OCR), calls the configured provider, persists the run and normalized invoice, then moves
the document to `review_required`. Failures move it to `failed` and record a sanitized error.
Retryable provider/storage failures are retried with backoff; permanent failures (missing
content, unsupported input, provider not configured) stop immediately and require an authorized
retry after the cause is fixed.

## Download authorization

Authorization always happens **before** a URL is generated.

`POST /documents/{id}/download-url` returns one of:

```json
{ "url": "https://…r2…", "mode": "presigned", "expires_in_seconds": 300 }
```

```json
{
  "url": "/api/v1/documents/{id}/content",
  "mode": "authenticated",
  "expires_in_seconds": null
}
```

- **R2:** a short-lived presigned GET URL (`PRESIGN_TTL_SECONDS`, 60–3600).
- **Local:** an authenticated API path; the browser must keep the session cookie.

`GET /documents/{id}/content` streams the bytes through the API, sets
`Content-Disposition: attachment` (RFC 5987 filename), `Cache-Control: private, no-store`,
`X-Content-Type-Options: nosniff` and a restrictive `Content-Security-Policy`. Missing storage
objects return `404`; storage failures return `503`.

For the detail-page preview, send `?disposition=inline`. The response uses
`Content-Disposition: inline`, `frame-ancestors 'self'` and the same cache/type protections; the
default remains an attachment so a normal download cannot be rendered as a page.

## Processing history

`GET /documents/{id}/extractions?limit=20` returns extraction runs newest first, 1–100 per page.
Each item includes provider, model, schema version, status, page count, sanitized error code/text,
start time and completion time. `raw_result_reference` is never exposed. All document readers can
view the history; cross-organization access is hidden with `404`.

## Validation

| Control | Behaviour |
|---|---|
| Extension allowlist | `.pdf`, `.jpg`, `.jpeg`, `.png` only |
| Declared MIME | Must be `application/pdf`, `image/jpeg` or `image/png`; parameters stripped |
| Magic bytes | PDF `%PDF-`, JPEG `FF D8 FF`, PNG signature; extension, declared type and detected type must agree |
| Size | 10 MB default (`MAX_UPLOAD_MB`, 1–50) |
| Pages | 25 default (`MAX_PAGES`, 1–100) for PDFs; images count as 1 |
| Encrypted PDFs | Rejected as `invalid_file` |
| Empty files | Rejected as `invalid_file` |
| Filename | Path components and control characters removed; stored for display only |
| Checksum | SHA-256 of the exact bytes, indexed by organization for future duplicate warnings |

Page counting runs PyMuPDF in a worker thread. PDF parsing of untrusted input is not sandboxed
yet; parser isolation/malware scanning is a Phase 5 hardening item.

## Storage and transaction behaviour

1. The file is read with a hard cap (`max size + 1` bytes).
2. Validation runs before any storage or database write.
3. A random object key is generated (`build_object_key`); the original filename is never used.
4. The file is written to private object storage.
5. The `documents` row is committed. If the commit fails, the object is deleted on a
   best-effort basis.

There is no public bucket URL. Downloads and short-lived URLs are added in a later task with
authorization before URL generation.

## Rate limiting

Uploads are limited per organization + user by an in-process sliding window
(`UPLOAD_RATE_LIMIT_ATTEMPTS`, default 30 per 300 seconds). With multiple API workers the
effective limit multiplies; Phase 5 replaces this with a shared limiter.

## Error codes

| Code | HTTP | Cause |
|---|---|---|
| `unsupported_file_type` | 415 | Extension, declared MIME or detected content mismatch |
| `file_too_large` | 413 | Exceeds `MAX_UPLOAD_MB` |
| `invalid_file` | 422 | Empty, corrupt, encrypted or unrecognized content |
| `page_limit_exceeded` | 422 | PDF exceeds `MAX_PAGES` |
| `forbidden` | 403 | Role lacks `documents.upload` or `documents.process` |
| `invalid_transition` | 409 | The document is not in a state that can be queued or retried |
| `document_busy` | 409 | Deletion was requested while extraction or automation is in flight |
| `queue_unavailable` | 503 | The processing queue is not configured |
| `not_found` | 404 | No active membership in the organization |
| `rate_limited` | 429 | Upload quota exceeded |
| `storage_unavailable` | 503 | Storage write failed |
| `csrf_failed` | 403 | Missing/mismatched CSRF token |

## Duplicate content

The checksum is stored and indexed with `organization_id`, but identical bytes are **not**
rejected. The same file can legitimately represent different invoices, and duplicate detection
belongs to deterministic validation (Phase 3), where it will be a review warning.

## Not implemented yet

- Antivirus scanning and image-dimension limits.
- Audit-log entries for document reads, downloads and processing events.

See [`../architecture/STATE_MACHINES.md`](../architecture/STATE_MACHINES.md) for lifecycle rules.
