# Invoice Upload API

Phase 2.2 adds the secure upload endpoint. It validates the file before anything is stored,
writes the original to private object storage, and creates a `documents` row with status
`uploaded`.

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
  "status": "uploaded",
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
| `forbidden` | 403 | Role lacks `documents.upload` |
| `not_found` | 404 | No active membership in the organization |
| `rate_limited` | 429 | Upload quota exceeded |
| `storage_unavailable` | 503 | Storage write failed |
| `csrf_failed` | 403 | Missing/mismatched CSRF token |

## Duplicate content

The checksum is stored and indexed with `organization_id`, but identical bytes are **not**
rejected. The same file can legitimately represent different invoices, and duplicate detection
belongs to deterministic validation (Phase 3), where it will be a review warning.

## Not implemented yet

- Background processing/queueing after upload (the document stays `uploaded`).
- Duplicate candidate warnings, antivirus scanning, image dimension limits.
- Upload/read UI in the web app.
- Audit-log entries for document reads/downloads.

See [`../architecture/STATE_MACHINES.md`](../architecture/STATE_MACHINES.md) for lifecycle rules.
