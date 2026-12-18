# DocuFlow AI — Implementation Plan

| Field | Value |
|---|---|
| Date | 2026-12-09 |
| Status | Active — Phases 1–4 implemented; Phase 5 hardening/QA partial; Phase 6 gated |
| Baseline | `docs/MASTER_PLAN.md` v1.0 |
| Audit | `docs/REPOSITORY_AUDIT.md` |
| Architecture decisions | `docs/adr/` |

> The progress log below is a historical record of implementation through 2026-12-11. It is not
> the current acceptance report. Current open work is tracked in
> [`RECOVERY_PLAN.md`](RECOVERY_PLAN.md); configure/test status and known gaps are in
> [`testing/CI.md`](testing/CI.md) and [`testing/E2E.md`](testing/E2E.md).

This plan translates the master plan's Phases 1–7 into small, reviewable tasks. It does not
change product scope. Every task is expected to land as a coherent change with tests and
documentation, and every phase ends at a human review gate.

---

## 1. Execution principles

1. One task = one focused change that can be reviewed and reverted independently.
2. No task starts before its dependencies are merged and green.
3. Every task adds or updates tests. "Tests not run" is reported honestly.
4. Every task that changes behaviour updates the relevant doc and `.env.example`.
5. No destructive DB/filesystem/deployment command without explicit approval.
6. No live external calls in automated tests; providers are always adapter-mocked.
7. The public demo stays fictional and sandbox-only at all times.
8. Stop at each phase gate and wait for approval.

---

## 2. Target structure (created incrementally)

```text
docuflow-ai/
  apps/
    web/                    # Next.js App Router + TypeScript
    api/                    # FastAPI app, domain, services, repositories
    worker/                 # thin entrypoint importing apps/api worker package
  packages/
    shared-types/           # generated/curated TS types shared by web
    api-client/             # typed fetch client
  infrastructure/
    docker/                 # Dockerfiles, compose overrides
    nginx/                  # reverse proxy config (Phase 6)
    scripts/                # backup/restore/migration helpers
  n8n/
    workflows/              # importable workflow JSON
    documentation/          # signing, credentials, callback setup
  docs/
    product/ architecture/ adr/ api/ security/ testing/ deployment/
  docker-compose.yml
  .env.example
  Makefile
  README.md
```

Root tooling: npm workspaces (`apps/web`, `packages/*`), Python project at `apps/api` with a
single lockfile. The worker reuses the API's packages — it is a separate **process**, not a
separate codebase (master plan §7.3).

---

## 3. Cross-cutting standards applied to every task

### 3.1 Backend

- Python 3.13, strict type hints, `ruff` (lint + format), `mypy` (or `pyright`) in CI.
- FastAPI routers stay thin; business logic lives in `domain/` and `services/`.
- SQLAlchemy 2.x async, `asyncpg` driver; no blocking I/O in request handlers.
- Pydantic v2 request/response models; no ORM serialization directly to API.
- Money: `NUMERIC(18,4)` in PostgreSQL, `Decimal` in Python, strings in JSON.
- Timestamps: `TIMESTAMPTZ`, stored/returned in UTC.
- UUID primary keys for externally addressable records.
- Alembic migrations only; naming conventions configured on metadata.
- Structured logging with `request_id`/`trace_id`; redaction of secrets and document content.
- Errors: stable envelope `{ "error": { "code", "message", "details", "request_id" } }`.

### 3.2 Frontend

- Next.js App Router, TypeScript strict mode, Tailwind + shadcn/ui.
- Business rules and authorization never implemented client-side.
- Server components for reads where practical; TanStack Query for interactive mutations.
- Accessible forms (labels, focus states, error text), status not conveyed by colour alone.
- Vitest + React Testing Library for components; Playwright for E2E.

### 3.3 Security baseline

- Argon2id password hashing; no password/hash in responses or logs.
- HttpOnly, `SameSite=Lax`, `Secure` (prod) session cookie; CSRF double-submit token.
- Central `require_org_role(...)` dependency on every tenant-scoped route.
- Upload validation by extension, declared MIME **and magic bytes**; size/page limits.
- Private object keys; authorization before presigned URL issuance.
- Rate limits on auth, upload, process, demo and webhook/callback routes.
- Cross-organization tests for each major resource type.

---

## 4. Phase 1 — Foundation

**Goal:** a bootable monorepo with database, migrations, auth foundation, design system and
local developer workflow. No invoice functionality yet.

**Exit gate (master plan §22):** local services start from documented commands; migrations work
on a clean database; health checks pass; no secrets committed.

| ID | Task | Depends | Acceptance criteria |
|---|---|---|---|
| 1.1 | Repository hygiene and docs scaffold | — | `docs/MASTER_PLAN.md` tracked; README with local prerequisites; `.gitattributes` fixes LF for scripts/Dockerfiles; `.gitignore` extended for Node/Next/Playwright while preserving Python/.env ignores; `.env.example` contains placeholders only; `Makefile` targets documented; `git status` shows no build artifacts. |
| 1.2 | Python environment and API skeleton | 1.1 | `apps/api/pyproject.toml` + lockfile; dedicated venv (not Anaconda base); `create_app()` factory; settings via `pydantic-settings`; `/api/v1/health`, `/ready`, `/version`; request-ID middleware; structured JSON logging; error envelope; `ruff`, `mypy`, `pytest` run. |
| 1.3 | Database layer and Alembic | 1.2 | Async engine/session; naming conventions; Alembic async env; initial migration creates `users`, `organizations`, `organization_members`, `sessions`, `invitations`; constrained FKs and unique indexes; migration applies to a clean `docuflow_test` DB and downgrades cleanly; migration test. |
| 1.4 | Auth foundation | 1.3 | Register, login, logout, `GET /users/me`; Argon2id hashing; opaque session token stored hashed; HttpOnly cookie; CSRF token endpoint + enforcement; login rate limit; generic forgot-password response; tests for happy path, wrong password, CSRF failure, session revocation. |
| 1.5 | Organization and membership foundation | 1.4 | Create org (creator = Owner); switch org; list members; role matrix (`owner/admin/reviewer/approver/viewer`); central authorization dependency; cross-org denial tests; no `organization_id` trusted from the client. |
| 1.6 | Frontend scaffold and design system | 1.1 | Next.js App Router + TS strict; Tailwind + shadcn/ui; navy/white/neutral tokens; app shell with org switcher; login/register pages wired to API; loading/empty/error states; accessible focus styles; Vitest + RTL configured with first component tests. |
| 1.7 | Local developer workflow | 1.2–1.6 | `docker-compose.yml` with Postgres + api + web + worker (healthchecks, volumes, no real secrets); documented native fallback; `make dev`, `make test`, `make migrate` work; `.env.example` matches compose; smoke test creates org and logs in. |
| 1.8 | API contract client | 1.5, 1.6 | OpenAPI schema exported; typed client generated into `packages/api-client`; web uses it for auth/org calls; type-check passes; no hand-written duplicated types. |
| 1.9 | CI baseline (optional, recommended) | 1.2–1.8 | GitHub Actions: install locked deps, lint, type-check, backend tests with Postgres service, frontend tests, build. Fails on lint/type/test errors. |

**Verification (planned commands, once files exist):**

```bash
make dev
make migrate
make test
npm run lint -ws
npm run typecheck -ws
```

---

## 5. Phase 2 — Document intake and extraction

**Goal:** upload a PDF/JPG/PNG, store it privately, process it durably and persist a
schema-validated invoice extraction (or a clear, recoverable failure).

**Exit gate:** a sample invoice produces persisted, schema-valid extraction or a clear error.

| ID | Task | Depends | Acceptance criteria |
|---|---|---|---|
| 2.1 | Object storage abstraction | 1.7 | `ObjectStorage` interface (`put`, `get`, `presign_get`, `delete`); filesystem adapter for dev/test; R2/S3-compatible adapter; presign TTL; no public bucket assumptions; adapter tests with temp dir/fake client. |
| 2.2 | Secure upload endpoint | 2.1 | Extension allowlist, MIME + magic-byte validation, 10 MB configurable max, page limit, checksum (SHA-256), random object key, size/type rejection tests, idempotency key support, audit event, rate limit. |
| 2.3 | Document model and lifecycle | 2.2 | `documents` migration (org, uploader, storage key, filename, mime, size, checksum, status, version); state transition validator; legal/illegal transition unit tests; list/detail endpoints with pagination and org scoping. |
| 2.4 | Durable job queue and worker | 2.3 | `jobs` table; `FOR UPDATE SKIP LOCKED` claim with lease/`locked_by`/`locked_at`; attempts; exponential backoff + jitter; terminal failure; concurrency test proves no double-claim; worker entrypoint. |
| 2.5 | PDF text extraction | 2.4 | PyMuPDF adapter runs in a thread (`anyio.to_thread`); page count and text length limits; timeout; generated fictional PDF fixtures; tests for digital PDF, scanned-only PDF, corrupt PDF. |
| 2.6 | OCR and AI extraction adapters | 2.5 | `OCRProvider` and `InvoiceExtractionProvider` interfaces; initial OpenAI implementation with strict schema; versioned `InvoiceExtractionV1`; prompt-injection hardening ("document is data"); timeouts/rate-limit classification; fully mocked tests. |
| 2.7 | Persist extraction and normalized invoice | 2.6 | `extraction_runs`, `invoices`, `invoice_items` migrations; Decimal normalization; nullable vs empty semantics; raw output stored only if retention policy allows; schema-validation failure is recoverable; tests. |
| 2.8 | Processing orchestration and retry | 2.7 | Statuses `uploaded → queued → processing → review_required | failed`; `POST /process`, `POST /retry` with permissions; attempt history; sanitized errors; audit events; API test with mocked provider; API returns 202 for accepted work. |

**Verification:** `pytest apps/api/tests -k "upload or extraction or worker"`; live smoke test
only when credentials exist and cost caps are configured.

---

## 6. Phase 3 — Validation, review and approval

**Goal:** deterministic validation, human review with edit history, and an atomic
approval + outbox event.

**Exit gate:** reviewer can correct a document; authorized approver can approve/reject;
unauthorized actions fail; audit trail is complete.

| ID | Task | Depends | Acceptance criteria |
|---|---|---|---|
| 3.1 | Validation rule engine | 2.7 | Rule registry with `rule_code`, severity, message, field path, expected/actual, rule version; required, arithmetic, line-item, date, duplicate-candidate, currency, tax checks; Decimal math; each rule unit-tested; runs are deterministic and independently testable. |
| 3.2 | Validation persistence and API | 3.1 | `validation_results` migration; revalidate endpoint; results ordered and bounded; pass/warning/error semantics; tests for each severity and for re-run replacement. |
| 3.3 | Invoice read/update with optimistic concurrency | 3.2 | `GET/PATCH /documents/{id}/invoice`; `version` check returns 409 on stale edit; Decimal strings in/out; line-item replace semantics; `field_changes` rows with before/after, actor, reason; authorization tests. |
| 3.4 | Review permissions and state transitions | 3.3 | Reviewer edits, Approver decides, Viewer read-only, Admin/Owner manage; backend-enforced; illegal transitions rejected; direct API bypass attempts denied; tests per role. |
| 3.5 | Submit and decision endpoints | 3.4 | `submit-for-approval`, `approve`, `reject`; approval row + document version snapshot; illegal state → 409; decision requires Approver; submit requires Reviewer+; idempotency key respected. |
| 3.6 | Atomic approval + outbox | 3.5 | Single DB transaction writes approval, document status, audit log and `outbox_events` row; failure injection proves rollback of all; separate workflow state untouched at this point; concurrency test (two approvers) yields one decision. |
| 3.7 | Document detail UI | 3.3, 3.5 | Source preview via authorized presigned URL; side-by-side editable fields and line items; validation panel; save conflict state; processing history; component tests; keyboard accessible. |
| 3.8 | Approvals queue and activity page | 3.7 | `/approvals` filters + pagination; approve/reject with comment; `/activity` audit timeline with actor/action/resource/time; empty/loading/error states; tests. |

**Verification:** backend unit + API tests; frontend component tests; Playwright flow
"upload → review → edit → approve" with seeded data (Phase 5 formalises E2E).

---

## 7. Phase 4 — n8n automation

**Goal:** approved invoices trigger exactly one logical, signed, idempotent sandbox workflow,
with retries, callbacks and execution history.

**Exit gate:** repeated delivery still produces one logical action; failures are retryable;
approval remains approved when automation fails.

| ID | Task | Depends | Acceptance criteria |
|---|---|---|---|
| 4.1 | Integration configuration | 3.6 | `integrations` table; encrypted secret storage with key from environment (never plaintext); masked read API; test-connection action; org-scoped authorization; secret never returned/logged. |
| 4.2 | Outbox dispatcher | 4.1 | Claims events with SKIP LOCKED; stable envelope (`event_id`, `event_type`, `occurred_at`, `organization_id`, `aggregate`, `data`, `trace_id`); Decimal-as-string; only allowlisted fields; attempts persisted. |
| 4.3 | Webhook signing and retry policy | 4.2 | HMAC-SHA256 over documented canonical string (`timestamp.body`) via constant-time compare; headers for signature version/timestamp/event ID; ±300 s replay window; exponential backoff + jitter; bounded retries; 4xx terminal vs 5xx/transient retry; dead-letter state. |
| 4.4 | n8n sandbox workflow WF-01 | 4.3 | Importable JSON + docs; verifies signature/timestamp; deduplicates by event ID; performs sandbox-only actions; authenticated callback; no real email/payment/customer effects. |
| 4.5 | Authenticated callback and execution state machine | 4.4 | `workflow_executions` migration; states `pending → dispatched → running → succeeded | failed | timed_out | retry_scheduled`; callback auth independent of public routes; callback cannot mutate approval state; tests for valid/invalid auth and replay. |
| 4.6 | Execution history and manual retry | 4.5 | List/detail with pagination; permission-checked retry; audit log entry; retry reuses stable event ID/idempotency key; tests. |
| 4.7 | Failure scenario suite | 4.6 | Duplicate delivery, replayed timestamp, invalid signature, 4xx no-retry, 5xx retry, exhausted retries → terminal, callback after failure; approval never reverts. |

**Verification:** pytest webhook/outbox suite; manual n8n sandbox test documented with test vector
(no live secrets committed).

---

## 8. Phase 5 — Security, demo and QA

**Goal:** demonstrate tenant isolation, abuse resistance, safe demo behaviour and measurable
quality.

**Exit gate:** critical security tests and core E2E flows pass; demo cleanup works; fixtures
contain no real data.

| ID | Task | Depends | Acceptance criteria |
|---|---|---|---|
| 5.1 | Threat model and security review | 4.7 | `docs/security/SECURITY.md` covers plan §14 threats + controls; route-by-route authz checklist signed off. |
| 5.2 | Rate limiting and abuse controls | 5.1 | Limits for auth, upload, process, retry, demo, callbacks; 429 with retry hints; upload quotas per org; page/size limits enforced; tests. |
| 5.3 | Cross-tenant and IDOR test matrix | 5.2 | Automated tests attempt read/write/download/approve/retry across organizations for documents, invoices, validation, approvals, integrations, executions, audit; all denied with 404/403 as designed. |
| 5.4 | Demo mode | 5.2 | `demo_sessions` with hashed token, expiry, quotas; isolated demo org namespace; three fictional fixtures (clean, missing field, arithmetic discrepancy); no arbitrary uploads; sandbox-only labelled actions; cleanup job; tests for expiry/quota/isolation. |
| 5.5 | AI evaluation harness | 2.6 (parallel) | ≥50 fictional/licensed fixtures with ground truth; script reports field accuracy, line-item accuracy, schema-valid rate, latency, estimated cost; versioned results; no fabricated claims; CI uses mocks. |
| 5.6 | E2E suite | 5.3–5.4 | Playwright: register/login → org → upload → process → review → approve → execution history; reject flow; processing failure + retry; automation failure + manual retry; cross-tenant denial; demo expiry. |
| 5.7 | Dependency and secret scanning | 5.1 | `pip-audit`, `npm audit`, secret scan; findings triaged; no high/critical unaddressed without documented acceptance. |
| 5.8 | Retention, deletion, privacy docs | 5.4 | Documented retention per data type; deletion removes DB rows and objects safely; third-party AI/OCR processing disclosed; `.env.example` updated. |

---

## 9. Phase 6 — Staging and operations (no deployment without approval)

| ID | Task | Depends | Acceptance criteria |
|---|---|---|---|
| 6.1 | Production images | 5.6 | Multi-stage Dockerfiles, non-root users, pinned bases, healthchecks, no build secrets; image size reviewed. |
| 6.2 | Compose + Nginx production config | 6.1 | Web/API/worker separate services; internal ports private; Nginx TLS, security headers, request-size limits, trusted proxy config; `/api` routing documented. |
| 6.3 | Backups and restore | 6.2 | Encrypted DB backup script, object-storage metadata/object backup procedure, documented retention; restore drill executed and recorded (not just claimed). |
| 6.4 | Migration and rollback runbook | 6.3 | Pre-deploy backup, forward-fix strategy, rollback steps, version tagging. |
| 6.5 | Staging deployment (gated) | 6.4 + host approval | Staging host ≥2 vCPU/4 GB confirmed; DNS/TLS verified; smoke tests pass; no production data touched. |
| 6.6 | Observability | 6.5 | Structured logs shipped, health/readiness, queue age and worker failure visibility, provider error/spend counters, alert thresholds documented. |

**Hard stop:** the 1 vCPU / 1.9 GB VPS described in the master plan is not approved for this
deployment. Phase 6 requires explicit human approval of host, DNS, TLS and credentials.

---

## 10. Phase 7 — Portfolio release

| ID | Task | Depends | Acceptance criteria |
|---|---|---|---|
| 7.1 | Truthful case study and README | 6.5 | Problem, architecture, security and limitations described; self-initiated showcase labelled as such; no invented customers, revenue, accuracy or savings. |
| 7.2 | Screenshots and demo script | 7.1 | Captured from the running app; deterministic demo steps; no fake metrics. |
| 7.3 | Handover pack | 7.2 | Architecture, API, security, testing, deployment and backup docs complete; known limitations listed; release tag. |

---

## 11. Dependencies and critical path

```text
1.1 → 1.2 → 1.3 → 1.4 → 1.5 → 1.8
1.1 → 1.6 ────────────────┘
1.2..1.6 → 1.7
1.7 → 2.1 → 2.2 → 2.3 → 2.4 → 2.5 → 2.6 → 2.7 → 2.8
2.7 → 3.1 → 3.2 → 3.3 → 3.4 → 3.5 → 3.6 → 3.7 → 3.8
3.6 → 4.1 → 4.2 → 4.3 → 4.4 → 4.5 → 4.6 → 4.7
4.7 → 5.1 → 5.2 → {5.3, 5.4} → 5.6
2.6 → 5.5 (parallel)
5.6 → 6.1 → 6.2 → 6.3 → 6.4 → 6.5 → 6.6
6.5 → 7.1 → 7.2 → 7.3
```

Parallelisable: 3.1 (rules) with 2.5/2.6; 1.6 (frontend shell) with 1.3–1.5; 5.5 (eval harness)
with Phase 3/4; 5.7 with 5.2.

---

## 12. Environment variable catalogue (names only; placeholders in `.env.example`)

Planned variables, to be introduced as tasks require them:

| Group | Variables |
|---|---|
| App | `APP_ENV`, `APP_NAME`, `APP_BASE_URL`, `APP_SECRET_KEY`, `LOG_LEVEL` |
| Database | `DATABASE_URL`, `TEST_DATABASE_URL`, `DB_POOL_SIZE` |
| Auth | `SESSION_COOKIE_NAME`, `SESSION_TTL_MINUTES`, `CSRF_COOKIE_NAME`, `COOKIE_SECURE` |
| Storage | `STORAGE_BACKEND`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`, `R2_ENDPOINT`, `LOCAL_STORAGE_PATH`, `PRESIGN_TTL_SECONDS` |
| AI/OCR | `OPENAI_API_KEY`, `OPENAI_MODEL`, `OCR_PROVIDER`, `AI_TIMEOUT_SECONDS`, `MAX_PAGES`, `MAX_UPLOAD_MB` |
| n8n | `N8N_WEBHOOK_URL`, `N8N_WEBHOOK_SECRET`, `WEBHOOK_REPLAY_WINDOW_SECONDS`, `OUTBOX_MAX_ATTEMPTS` |
| Demo | `DEMO_MODE`, `DEMO_SESSION_TTL_MINUTES`, `DEMO_REVALIDATE_QUOTA`, `DEMO_REVIEW_QUOTA`, `DEMO_APPROVAL_QUOTA`, `DEMO_SESSION_RATE_LIMIT_*`, `DEMO_CLEANUP_INTERVAL_SECONDS` |
| Email | `EMAIL_PROVIDER`, `EMAIL_FROM`, `EMAIL_API_KEY` |
| Frontend | `NEXT_PUBLIC_API_BASE_URL`, `NEXT_PUBLIC_APP_NAME` |

Custom secrets encryption uses a dedicated key (e.g. `INTEGRATION_SECRET_KEY`) added in Phase 4.
No real values are committed to documentation.

---

## 13. Quality gates

| Gate | Commands (once scaffolding exists) |
|---|---|
| Backend lint/format | `ruff check .`, `ruff format --check .` |
| Backend types | `mypy apps/api` (or `pyright`) |
| Backend tests | `pytest` against `docuflow_test` PostgreSQL |
| Migrations | `alembic upgrade head` on empty DB, then `downgrade base` |
| Frontend lint/types | `npm run lint -ws`, `npm run typecheck -ws` |
| Frontend tests | `npm run test -ws` |
| E2E | `npx playwright test` (Phase 5+) |
| Security | `pip-audit`, `npm audit`, cross-tenant suite |

A task is not complete if any applicable gate fails. Commands must be reported exactly as run.

---

## 14. Definition of done (per task)

1. Code follows layering and type-hint rules.
2. New behaviour has tests; failure and authorization paths included where relevant.
3. Migrations exist for schema changes and apply/downgrade cleanly.
4. `.env.example` and relevant docs updated.
5. Lint/format/type/test commands run and results reported verbatim.
6. No secrets, document contents, or stack traces exposed.
7. Files changed and manual verification steps reported.
8. Known limitations and the next task are stated.

---

## 15. Out of scope (all phases unless separately approved)

- Any document type other than supplier invoices.
- Billing, plans, or payment collection.
- Mobile apps.
- Redis, Kafka, Celery, Kubernetes, microservices, service mesh.
- Local LLM inference on the VPS.
- Real payments, real customer emails, or real accounting writes.
- Production deployment, DNS/firewall changes, or production data access.
- Claims of measured accuracy or business outcomes before the evaluation exists.

---

## 16. Phase 0 approvals (resolved 2026-12-09)

All decisions blocking Phase 1 are approved. The full record is in `docs/DECISIONS.md`.

| Decision | Resolution |
|---|---|
| Monorepo/runtime | npm workspaces + Python 3.13 |
| Python tool | `uv` with `pyproject.toml` + `uv.lock` |
| Database | Dedicated `docuflow_dev` (and `docuflow_test`) on the existing PostgreSQL 18 |
| Auth | Server-side opaque sessions + HttpOnly cookie + CSRF double-submit |
| Storage | Local filesystem adapter now, R2 behind the same interface later |
| Demo | Prepared fictional invoices only; no public arbitrary upload |
| Deployment | No staging until a ≥2 vCPU / 4 GB host is approved |
| Baseline commit | Plan, audit, plan and ADRs committed before Phase 1 |

Still to confirm in their own phases (not blockers for task 1.1):

- OpenAI model, vision-OCR path and text-quality threshold (ADR-0005, Phase 2).
- Callback authentication style (ADR-0008, Phase 4).
- Whether to enable PostgreSQL RLS later (ADR-0007, review after Phase 3).
- Testcontainers vs dedicated test database in CI (ADR-0013, Phase 1).
- Optional CI baseline task 1.9 and `pre-commit` hooks.

Phase 1 starts with task **1.1** only, after the baseline commit. Task 1.2 installs `uv`;
task 1.3 needs a PostgreSQL role able to create `docuflow_dev` and `docuflow_test`.

---

## 17. Progress log

| Date | Task | Status | Notes |
|---|---|---|---|
| 2026-12-09 | Phase 0 — audit, plan, ADRs | Complete | Baseline commit `d68a7b2`; approvals in `docs/DECISIONS.md` |
| 2026-12-09 | 1.1 Repository hygiene and docs scaffold | Complete | `.gitattributes`, `.editorconfig`, extended `.gitignore`, `.env.example`, `README.md`, `Makefile` |
| 2026-12-09 | 1.2 Python environment and API skeleton | Complete | uv 0.13.13, Python 3.13.18 managed environment; FastAPI factory, settings, JSON logging, request IDs, error envelope, health/ready/version; 13 tests, ruff and mypy clean |
| 2026-12-09 | 1.3 Database layer and Alembic | Complete | `docuflow_app` least-privilege role, `docuflow_dev`/`docuflow_test`; async SQLAlchemy engine/session; initial migration (`users`, `organizations`, `organization_members`, `sessions`, `invitations`); migration round-trip and constraint tests; 20 tests total |
| 2026-12-09 | 1.4 Authentication foundation | Complete | Argon2id, register/login/logout/logout-all/me, opaque hashed sessions, HttpOnly cookies, CSRF double-submit, per-process rate limits, production cookie/secret validation; 34 tests total |
| 2026-12-09 | 1.5 Organization and membership | Complete | Org create/list/detail/update, member list, active-org cookie, centralized permission dependencies, slug handling, cross-tenant denial and RBAC tests; 50 tests total; no schema change |
| 2026-12-09 | 1.6 Frontend scaffold | Complete | Next.js 16 + Tailwind 4 + shadcn-style UI, auth pages, app shell, org switcher, session/org providers, typed API client, 8 Vitest/RTL tests, lint/typecheck/build clean |
| 2026-12-09 | 1.7 Local developer workflow | Complete | Docker Compose (Postgres 18, API, worker, web) with healthchecks, auto-migrations, test DB init, volumes, generated local env file; verified stack and proxied auth flow; Makefile targets documented; 51 backend + 8 frontend tests |
| 2026-12-09 | 1.8 Typed API client | Complete | OpenAPI export script, committed schema snapshot, `openapi-typescript` generated types, curated `@docuflow/api-client` (CSRF/errors), web migrated to the package, 6 client tests + 8 web tests |
| 2026-12-10 | 1.9 CI baseline | Complete | GitHub Actions: backend (Postgres 18 service, Ruff, mypy, Pytest, Alembic check), frontend (lint, typecheck, tests, build), OpenAPI/client drift check; workflow runs on GitHub |
| 2026-12-10 | 2.1 Object storage abstraction | Complete | Async `ObjectStorage` contract, atomic local adapter, R2/S3 adapter with presigning, safe random keys, production R2 requirement, 24 storage/config tests (75 backend total) |
| 2026-12-10 | 2.2 Secure upload endpoint | Complete | Org-scoped upload with `documents.upload` RBAC, extension/MIME/magic-byte validation, 10 MB/25-page limits, SHA-256, private random keys, upload rate limits, `documents` migration, 13 upload tests (88 backend total) |
| 2026-12-10 | 2.3 Document lifecycle and reads | Complete | Legal transition matrix (`failed -> queued` retry extension), version increments, paginated list/status filter, detail, authorized presigned/streamed downloads, read permissions for all roles, 22 new tests (110 backend total) |
| 2026-12-10 | 2.4 Durable job queue and worker | Complete | `jobs` migration, `FOR UPDATE SKIP LOCKED` claiming with leases, attempt tracking, jittered exponential backoff, terminal failures, lease recovery, worker loop; 11 new tests (121 backend total) |
| 2026-12-10 | 2.5 PDF text extraction | Complete | `DocumentTextExtractor` contract, PyMuPDF per-page text extraction in a worker thread, page/text limits, scanned detection, corrupt/encrypted handling, 8 fictional-PDF tests (129 backend total) |
| 2026-12-10 | 2.6 OCR and AI extraction adapters | Complete | Versioned `InvoiceExtractionV1` schema, Decimal/date/currency validation, OpenAI HTTP client, vision OCR adapter, structured JSON extraction, prompt-injection wrapping, retry classification, 21 mocked tests (150 backend total) |
| 2026-12-10 | 2.7 Persist extraction runs and invoices | Complete | `extraction_runs`, `invoices`, `invoice_items` migration, run lifecycle helpers, one invoice per document with versioning, atomic item replacement, Decimal/NUMERIC persistence, no raw output storage, 4 persistence tests (154 backend total) |
| 2026-12-10 | 2.8 Processing orchestration and retry | Complete | Uploads enqueue `extract_invoice`; worker wires text/OCR/AI, document transitions, persisted runs, retry classification and permanent failures; `POST /documents/{id}/process|retry` with `documents.process`; typed client regenerated; 18 new tests (172 backend total) |
| 2026-12-10 | 3.1 Validation rule engine | Complete | Pure snapshot/context contracts; 19 rule codes across required, totals, line items, dates, currency, tax and duplicate candidates; severity ordering, tolerances and rule versions; 29 rule tests (201 backend total) |
| 2026-12-10 | 3.2 Validation persistence and API | Complete | `validation_results` migration, organization-scoped duplicate lookup, tolerance from organization settings, validation after extraction and retry recovery, GET/revalidate endpoints, ordered/bounded findings, 16 new tests (217 backend total) |
| 2026-12-10 | 3.3 Invoice read/update with optimistic concurrency | Complete | `field_changes` migration; GET/PATCH invoice; row-locked version checks with 409 details; Decimal strings; line-item replacement/renumbering; edit history with actor/reason; same-transaction revalidation; reviewer-only edit permission; 22 new tests (239 backend total) |
| 2026-12-10 | 3.4 Review permissions and state transitions | Complete | Separate `documents.submit` and `documents.decide` permissions; submit/approve/reject endpoints with role checks in dependency and service; row-locked version checks; illegal transitions rejected; reviewer/approver/viewer matrices; 39 new tests (278 backend total) |
| 2026-12-10 | 3.5 Submit and decision endpoints | Complete | `approvals` and `idempotency_keys` migrations; decision actor/comment and invoice-version snapshot; organization-scoped 24-hour idempotent replay and conflict detection; decisions require an invoice; 12 new tests (290 backend total) |
| 2026-12-10 | 3.6 Atomic approval + outbox | Complete | `audit_logs` and `outbox_events` migrations; decision transaction writes status, approval, audit, pending outbox and idempotency together; failure injection rolls everything back; concurrent approvers yield one decision; 292 backend total |
| 2026-12-10 | 3.7 Document detail UI | Complete | `/documents` list and `/documents/[id]` review screen with authorized inline source preview, editable fields/line items, save-conflict state, validation panel, review actions, extraction history endpoint; typed client document/invoice/validation/review/extraction methods; 12 new web + 4 client + 5 backend tests (297 backend, 20 web, 10 client) |
| 2026-12-10 | 3.8 Approvals queue and activity page | Complete | Organization approvals queue API with status/search/pagination; audit timeline API with filters and actor details; `/approvals` decision cards with comments; `/activity` timeline; role gating, empty/loading/error states; 16 backend + 5 web + 2 client tests (313 backend, 25 web, 12 client) |
| 2026-12-10 | 4.1 Integration configuration | Complete | `integrations` migration; AES-GCM encrypted n8n webhook URL/signing secret; masked read API; create/update/test-connection; production HTTPS/private-address checks; Owner/Admin permissions; 23 new backend + 1 client test (336 backend, 13 client) |
| 2026-12-10 | 4.2 Outbox dispatcher | Complete | `dispatching` claim with `SKIP LOCKED`, lock/error fields migration, stable envelope with allowlisted Decimal/date data, active-integration resolution, HTTP dispatch and attempt tracking; approval payload enriched with invoice summary; worker runs dispatcher and extraction loops; 7 new backend tests (343 backend total) |
| 2026-12-10 | 4.3 Webhook signing and retry policy | Complete | HMAC-SHA256 signed raw body with version/timestamp/event/trace headers; 408/425/429/5xx/network retry with jittered exponential backoff; other 4xx terminal; `dead_letter` status; stale-claim reclaim; 6 new outbox tests (349 backend total) |
| 2026-12-10 | 4.4 n8n sandbox workflow WF-01 | Complete | Importable workflow with raw-body HMAC verification, ±300 s timestamp check, event-type validation, static-data deduplication, sandbox callback payload and authenticated callback node; environment/import docs; 6 Node tests (349 backend + 6 workflow) |
| 2026-12-10 | 4.5 Authenticated callback and execution state machine | Complete | `workflow_executions` migration; dispatcher creates per-event execution records across dispatched/running/retry_scheduled/failed; HMAC-authenticated callback route outside CSRF/browser auth; running/succeeded/failed/timed_out transitions; replay idempotency and conflict guards; callback cannot mutate approval; 6 new backend tests (355 backend) + 6 workflow tests |
| 2026-12-10 | 4.6 Execution history and manual retry | Complete | Paginated execution list/detail APIs with status/integration filters; permission-checked retry only for failed/timed-out executions; stable event ID reused, event requeued and attempt budget reset; `workflow.retry_requested` audit entry; client methods and 6 new backend + 1 client test (361 backend, 14 client) |
| 2026-12-10 | 4.7 Failure scenario suite | Complete | End-to-end tests for duplicate dispatch, invalid signature, replayed timestamp, 4xx terminal, 5xx retry, exhausted dead-letter, duplicate callback, callback-after-failure, timed-out callback and approval immutability; 9 new backend tests (370 backend + 6 workflow) |
| 2026-12-10 | 5.1 Threat model and security review | Complete | `docs/security/SECURITY.md` covering 14 threat categories, trust boundaries, secrets/logging, tenant isolation, route-by-route authorization checklist and residual deployment blockers; 370 backend + 6 workflow tests referenced |
| 2026-12-10 | 5.2 Rate limiting and abuse controls | Complete | PostgreSQL shared fixed-window limiter with atomic counters and hashed keys; limits for auth, upload (user + org quota), process, revalidate, review, integrations, execution retry and callbacks; `Retry-After` headers; 10 new tests (380 backend) |
| 2026-12-10 | 5.3 Cross-tenant and IDOR test matrix | Complete | 41-case matrix covering every org/document route, mixed own-path/foreign-resource IDOR attempts, active-org cookie abuse, list/filter leakage, viewer/reviewer/approver role denials and a cross-tenant callback rejection; `docs/testing/TENANT_ISOLATION.md` (421 backend total) |
| 2026-12-11 | 5.4 Demo mode | Complete | Isolated demo user/organization per session with hashed token, 60-minute expiry and per-action quotas; three prepared fictional fixtures; uploads, extra organizations, live processing and integration configuration blocked in code; approval automation simulated without HTTP; worker cleanup deletes rows and objects; `/demo` entry page and sandbox banner; 8 new backend + 1 client test (429 backend, 25 web, 15 client) |
| 2026-12-11 | 5.5 AI evaluation harness | Complete | `evaluation/` package with 60 deterministic fictional fixtures, versioned fixture schema, mock replay provider for CI, optional live OpenAI mode, schema/field/line-item/latency/cost metrics, per-field results and committed mock validation result; 5 new tests (434 backend, 25 web, 15 client) |
| 2026-12-11 | 5.6 E2E suite | Complete | Playwright + Chromium suite with combined API/worker and deterministic OpenAI/webhook stub; initial browser coverage for auth, org creation, review/edit/submit/approve, reject, processing retry, automation retry, cross-tenant denial, demo fixtures and demo expiry; CI E2E job and artifacts. The suite has since expanded; see [`testing/E2E.md`](testing/E2E.md). |
| 2026-12-11 | 5.7 Dependency and secret scanning | Complete | `pip-audit` 0 known vulnerabilities; `npm audit` 0 vulnerabilities across 601 dependencies; high-confidence tracked-file secret scanner with unit tests and CI gates; triage documented in `docs/security/DEPENDENCY_SECURITY.md` (3 scanner tests; 437 backend total) |
| 2026-12-11 | 5.8 Retention, deletion and privacy docs | Complete | Authorized `documents.delete` endpoint with object/row cascade and audit; optional age-based retention worker; privacy notice and retention policy covering AI/OCR, storage, n8n and backups; 5 deletion tests, 3 cross-tenant role cases and 1 client test (442 backend, 16 client); `.env.example` retention settings |
| - | 6.1 Production images | Next | Multi-stage Dockerfiles, non-root users, pinned bases, healthchecks and no build secrets |
