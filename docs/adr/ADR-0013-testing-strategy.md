# ADR-0013 — Testing strategy with PostgreSQL integration tests

- **Status:** Proposed
- **Date:** 2026-12-09
- **Related:** Master plan §15; engineering rules

## Context

The domain relies on PostgreSQL-specific behaviour: `FOR UPDATE SKIP LOCKED`, `NUMERIC`,
`JSONB`, partial indexes and transactional outbox semantics. Testing against SQLite would hide
concurrency and type bugs. The repo currently has no test infrastructure or test database.

## Decision

- **Backend:** Pytest with a dedicated PostgreSQL database (`docuflow_test`), created/migrated
  from Alembic per test session. Each test runs in a transaction that is rolled back, except
  concurrency/worker tests that use isolated committed data and clean up explicitly.
- Unit tests cover pure domain logic (state transitions, validation rules, money math, signing
  canonicalisation) without a database.
- API tests use `httpx.AsyncClient` against the real app with dependency overrides only for
  external providers (AI/OCR/storage network calls).
- Worker tests exercise real claiming (`SKIP LOCKED`), leases, retries and idempotency.
- Webhook tests cover valid/invalid signatures, stale timestamps, duplicate event IDs and
  callback authentication.
- Security tests: cross-organization access matrix and unauthorized role attempts.
- **Frontend:** Vitest + React Testing Library for components and states; Playwright for E2E
  flows once upload/review/approval exist.
- **AI evaluation:** separate harness with ≥50 fictional/licensed fixtures, versioned ground
  truth, metrics for field/line-item accuracy, schema-valid rate, latency and cost. Not part of
  the fast CI suite; run on demand and record results.
- CI runs lint, type-check, backend tests with a PostgreSQL service, frontend tests and build.
- No test may call a real AI provider, send email, or touch production data.

## Alternatives considered

1. **SQLite for speed** — rejected: incompatible semantics for the critical concurrency paths.
2. **Mock the ORM entirely** — hides SQL/transaction bugs; rejected for integration tests.
3. **Testcontainers** — good isolation, but adds Docker dependency inside CI/dev; a dedicated
   database with per-test cleanup is sufficient and faster on the current host (Docker daemon
   not running at audit time).

## Consequences

- Developers need a reachable PostgreSQL instance and a `TEST_DATABASE_URL`.
- Test isolation requires care; a failed test must not leave rows behind.
- Concurrency tests are slower but essential; keep them in a clearly marked group.

## Open questions

- Whether to enable Testcontainers later for CI portability.
- Minimum coverage thresholds (recommended: no vanity global gate; require tests on changed
  domain/service code).
