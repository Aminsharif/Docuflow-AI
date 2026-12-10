# Object Storage

Phase 2.1 introduces one async storage contract with two adapters. Documents are never stored in
PostgreSQL; only metadata and random object keys are.

## Interface

`app/storage/base.py`:

```python
class ObjectStorage(Protocol):
    async def put(key, data, *, content_type) -> None
    async def get(key) -> bytes
    async def exists(key) -> bool
    async def delete(key) -> None
    async def presigned_get_url(key, *, expires_in) -> str | None
    async def healthcheck() -> bool
```

`presigned_get_url` returns `None` for adapters that cannot presign (local); a route must stream
the object after authorization in that case. It never produces a URL on its own authority.

## Adapters

| Adapter | Use | Behaviour |
|---|---|---|
| `LocalFilesystemStorage` | Development and tests | Atomic writes under a private directory, traversal validation, no presigning |
| `R2ObjectStorage` | Staging/production | S3-compatible client for Cloudflare R2, path-style addressing, presigned GET, no public ACL |

Both implementations offload blocking I/O to worker threads via `anyio.to_thread`, so request
handlers and workers remain async.

## Object keys

- Generated with `build_object_key(extension)` → 32-hex UUID plus an optional lowercase extension.
- `validate_object_key` rejects empty keys, traversal (`..`), absolute paths, backslashes,
  duplicate slashes and unexpected characters.
- Nested keys such as `organizations/{org_id}/documents/{document_id}/invoice.pdf` are allowed
  for future organisation, but the current helper creates flat random keys.
- User filenames are never used as object keys.

## Configuration

| Variable | Default | Notes |
|---|---|---|
| `STORAGE_BACKEND` | `local` | `local` or `r2` |
| `LOCAL_STORAGE_PATH` | `./.local-storage` | Git-ignored private directory |
| `PRESIGN_TTL_SECONDS` | `300` | 1–3600 seconds |
| `R2_ACCOUNT_ID` | — | Required for R2 |
| `R2_ACCESS_KEY_ID` | — | Required for R2 |
| `R2_SECRET_ACCESS_KEY` | — | Required for R2 |
| `R2_BUCKET` | — | Private bucket |
| `R2_ENDPOINT` | derived | `https://{account}.r2.cloudflarestorage.com` if omitted |

Two startup validations apply:

- If `STORAGE_BACKEND=r2`, account, access key, secret and bucket must all be present.
- In production, `STORAGE_BACKEND` must be `r2`. Local storage is development/test only.

Credentials live only in the environment / git-ignored `.env`; they are never returned by the
API or written to logs.

## Security properties

- Keys are random and server-generated; traversal attempts fail validation.
- Local writes are written to a temporary file and atomically renamed.
- R2 requests use signature v4 and path-style addressing against the configured endpoint.
- No public ACL is set. The bucket must remain private with no public base URL.
- Presigned URLs are short-lived and must only be issued **after** the API authorizes the
  requesting user and organization (implemented with document endpoints in task 2.2).
- Storage errors are translated to safe `StorageError` / `StorageNotFound` messages; provider
  responses and credentials are not exposed.

## Tests

`apps/api/tests/test_storage.py` covers:

- key generation and unsafe-key rejection;
- local round trip, overwrite, nested keys, missing objects, idempotent delete and healthcheck;
- factory selection;
- offline R2 presigning (no network);
- R2 configuration requirements and production restrictions.

## Not implemented yet

- Upload validation (extension/MIME/magic bytes), size/page limits and checksums (task 2.2).
- Authorization before presigning (task 2.2), download endpoints and short-lived local streaming.
- Malware scanning, object lifecycle rules and retention deletion (Phase 5/6).
- R2 integration tests against a real bucket; no credentials are configured in this environment.
