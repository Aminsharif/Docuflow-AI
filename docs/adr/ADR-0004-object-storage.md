# ADR-0004 — Private object storage abstraction

- **Status:** Accepted (2026-12-09)
- **Date:** 2026-12-09
- **Related:** Master plan §5.3, §7.1, §8.1

## Context

Original documents are sensitive and must be stored privately under random keys. Production
targets Cloudflare R2 or an S3-compatible provider. Local development must not require a cloud
account, and automated tests must not perform network calls.

## Decision

Define an `ObjectStorage` interface and provide two implementations:

- `LocalFilesystemStorage` — dev/test; random keys under a configured private directory; signed
  URL replaced by an authenticated API download endpoint (or a short-lived signed token).
- `R2Storage` — production/staging; S3-compatible client; private bucket; presigned GET with short
  TTL issued **only after authorization**.

Rules:

- Object keys are random (UUID-based), never user filenames.
- Buckets are private; no public ACLs and no public base URLs.
- Bytes are validated before write (extension, MIME, magic bytes, size, page count).
- Deletion is audited and removes both metadata and object; soft-delete precedes hard delete.
- Adapters are selected by `STORAGE_BACKEND`; the domain never imports a vendor SDK directly.

## Alternatives considered

1. **Store files in PostgreSQL** — simple, but bloats backups and is not the plan's design.
2. **MinIO container for local dev** — closer to S3, but adds a container and credentials; not
   needed when a filesystem adapter exists.
3. **Direct browser upload to R2** — faster for large files, but complicates validation and
   authorization; defer until measured need.

## Consequences

- Presigned URLs in local dev differ from production; the API exposes one
  `POST /documents/{id}/download-url` contract that hides the difference.
- Testing storage logic requires only a temp directory.
- R2 configuration is isolated behind env vars and never exposed to the browser.

## Open questions

- Confirm R2 account/bucket/region and lifecycle rules (not configured yet).
- Presign TTL (start: 300 s).
- Whether derived previews (page images) are stored or generated on demand (start: on demand,
  with caching only if needed).
