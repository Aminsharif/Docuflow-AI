# Security, Privacy and Threat Model

- **Status:** Engineering review complete, product-owner acceptance pending
- **Date:** 2026-12-10
- **Scope:** DocuFlow AI Release 1 codebase and local/demo deployment model
- **Related:** Master plan §14, ADR-0002, ADR-0004, ADR-0007, ADR-0008, ADR-0010

This document is a threat model and implementation checklist, not a certification. It does not
claim legal compliance, penetration-test completion or production readiness.

## Assets

| Asset | Sensitivity |
|---|---|
| Original invoice PDFs/images | Customer business data, potentially personal data |
| Extracted invoice fields and line items | Financial data |
| AI/OCR prompts and provider responses | May contain document content; raw responses are not stored |
| Sessions, password hashes, CSRF tokens | Authentication material |
| Integration signing secrets and callback secret | Automation credentials |
| Approval decisions, field changes, audit/outbox/execution records | Business and accountability records |
| Encryption keys, database credentials, provider keys | Infrastructure secrets |

## Trust boundaries

```text
Browser (untrusted input, session cookie)
  -> Next.js web (no business authorization; same-origin proxy)
  -> FastAPI API (authorization authority)
  -> PostgreSQL (source of truth)
  -> Object storage (private originals)
  -> Worker (jobs + outbox)
  -> AI/OCR provider (external processor)
  -> n8n sandbox (external automation)
  -> DocuFlow callback endpoint (HMAC-authenticated)
```

Uploaded document text and AI output are always treated as untrusted data. AI never makes approval
or external-action decisions.

## Threat model and controls

| # | Threat | Current controls | Residual risk / next action |
|---|---|---|---|
| 1 | Cross-tenant data exposure | Organization-scoped dependencies; every org/document query scoped by membership; cross-org resources return `404`; unique org/member constraints; 41-case automated cross-tenant/IDOR matrix | App-level scoping only; no PostgreSQL row-level security. The matrix covers every current route (task 5.3). |
| 2 | Malicious file upload | Extension + declared MIME + magic-byte checks; 10 MB and 25-page limits; random private keys; PyMuPDF parsing in a worker thread; no public bucket | No malware scanner, parser sandbox or image-dimension limits. Must be closed before arbitrary public demo uploads (5.2/5.4/5.8). |
| 3 | Prompt injection in documents | Explicit extraction-only system prompts; document text delimited and labelled untrusted; no tools/functions; Pydantic schema validation; AI never approves or triggers actions; fixtures include prompt-injection text | Provider/model behavior can still be manipulated; no live red-team result yet. Task 5.5 harness is implemented; live evaluation is manual. |
| 4 | Webhook spoofing/replay | HMAC-SHA256 over version/timestamp/raw body; constant-time verification; ±300 s replay window; stable event IDs; duplicate callback idempotency; authenticated callback route outside CSRF; n8n verification accepts an optional previous signing secret during rotation | No separate callback secret; API-side integration-secret rotation/rewrap is not implemented; n8n dedup uses static data and can race. |
| 5 | Credential leakage | Secrets only server-side; integration config AES-GCM encrypted; masked API responses; JSON log allowlist; httpx request logging suppressed; `.env` git-ignored | Key rotation/rewrap not implemented; no external secrets manager integration. |
| 6 | Brute force/abuse | PostgreSQL-backed shared fixed-window limits for login, registration, upload (user + organization quota), process, revalidate, review, integration management, execution retry, callbacks and demo creation; per-demo action quotas; `429` with `Retry-After`; hashed counter keys | Fixed-window boundary bursts and trusted-proxy IP handling remain. |
| 7 | Data loss | PostgreSQL transactions; object storage writes before commit with best-effort cleanup; outbox/execution records persisted; authorized deletion removes rows and objects; optional age-based document retention | No encrypted off-server backups or restore drill (6.3); no audit/outbox automatic pruning. |
| 8 | Session theft / CSRF | Opaque server-side sessions; HttpOnly session cookie; Secure in production; SameSite=Lax; double-submit CSRF on unsafe API routes; session revocation/logout-all | No device management, MFA or anomaly detection. ADR-0002 scope. |
| 9 | SSRF via integration test/dispatch | Production requires HTTPS and rejects literal private/loopback IPs; URL credentials rejected; timeouts; no redirects | Hostname DNS rebinding/internal-host resolution is not blocked; no outbound allowlist. Tighten before untrusted integration administration (5.2). |
| 10 | Unauthorized approval / bypass | `documents.decide` enforced in route dependency and service; document row lock + version checks; submit/decide permission split; callbacks only update `workflow_executions`; approval/outbox atomic | Owner/Admin can decide by design; no separation-of-duties policy yet. Reviewer/approver assignment is not implemented. |
| 11 | AI or automation mutates approval | AI path has no approval code; callbacks cannot touch documents/approvals; automation failure leaves approval unchanged | Integration/credential compromise could send events elsewhere; outbound allowlist and API-side HMAC rotation remain future work. |
| 12 | Log/data leakage | Structured JSON allowlist; no document text/provider raw output in logs; sanitized errors; callback summaries allowlisted; no stack traces to clients | Third-party AI/OCR provider retention/training terms are not yet documented (5.8). |
| 13 | Supply-chain/dependency risk | Lockfiles (`uv.lock`, `package-lock.json`); pinned versions; mocked provider tests; `pip-audit` and `npm audit` clean at implementation time; high-confidence tracked-file secret scan in CI | No automated dependency-update bot, SBOM, container scan or git-history secret scan. |
| 14 | Demo misuse / real side effects (master §14) | Isolated demo user + organization per session; prepared fictional fixtures; uploads, extra organization creation, live processing and integration configuration blocked in code; per-action quotas; approval automation is simulated without HTTP; expiry and worker cleanup | Demo cleanup is periodic rather than immediate; cleanup failures are logged but not alerted. No public deployment yet. |
| 15 | Privacy and deletion rights | Document deletion commits a `deleting` tombstone and durable cleanup job; the worker removes the object, dependent rows and writes an audit entry; retention policy documented; AI/OCR/storage/n8n subprocessors disclosed; fictional demo data only | No organization self-service deletion, legal-hold support, automatic audit pruning or production privacy contact. Deletion waits for in-flight extraction/automation to finish. |

## Authentication and authorization model

- Passwords hashed with Argon2id via `pwdlib`; opaque session tokens are stored server-side and sent
  in an HttpOnly cookie.
- Unsafe `/api/v1` routes require the `X-CSRF-Token` header matching the readable CSRF cookie.
- Authorization is enforced by FastAPI dependencies and repeated in services for review actions.
- Organization membership and document ownership are resolved server-side. The active-organization
  cookie is a UI hint only.
- Cross-tenant resources return `404` rather than confirming existence.
- Frontend guards are UX only; they are not a security control.

## Route-by-route authorization checklist

Legend: **Public** = no session required; **Auth** = valid session; **CSRF** applies to all routes
under `/api/v1` except the HMAC callback. `Org*` and `Document*` dependencies resolve membership or
document ownership and return `404` when the resource is not visible.

### Operations and authentication

| Method | Path | Auth | Permission / protection | Tenant scope |
|---|---|---|---|---|
| GET | `/health` | Public | Liveness only | n/a |
| GET | `/ready` | Public | DB readiness; 503 if down | n/a |
| GET | `/version` | Public | Name/version/environment only | n/a |
| GET | `/auth/csrf` | Public | Issues/rotates CSRF cookie | n/a |
| POST | `/auth/register` | Public | IP rate limit + CSRF | n/a |
| POST | `/auth/login` | Public | IP+email rate limit + CSRF | n/a |
| POST | `/auth/logout` | Auth | Revokes current session + CSRF | Self |
| POST | `/auth/logout-all` | Auth | Revokes all user sessions + CSRF | Self |
| GET | `/users/me` | Auth | Self only | Self |

### Public demo

| Method | Path | Auth | Permission / protection | Tenant scope |
|---|---|---|---|---|
| POST | `/demo/sessions` | Public | CSRF + IP rate limit; `DEMO_MODE` must be enabled | Creates isolated demo org/user/session |
| GET | `/demo/session` | Demo auth | Active demo session only | Current demo session |

Demo sessions cannot upload, create organizations, process documents, manage integrations or retry
executions. Approval automation is simulated without HTTP. See `docs/architecture/DEMO_MODE.md`.

### Organizations, members and queues

| Method | Path | Auth | Permission | Tenant scope |
|---|---|---|---|---|
| GET | `/organizations` | Auth | Member of returned orgs only | User's memberships |
| POST | `/organizations` | Auth | Authenticated user; creator becomes owner | New org |
| GET | `/organizations/current` | Auth | Active-org cookie membership check | Cookie org |
| GET | `/organizations/{id}` | Auth | `organization.read` | Path org |
| PATCH | `/organizations/{id}` | Auth | `organization.manage` | Path org |
| GET | `/organizations/{id}/members` | Auth | `members.read` | Path org |
| POST | `/organizations/{id}/switch` | Auth | `organization.read` membership check | Path org |
| GET | `/organizations/{id}/approvals` | Auth | `documents.decide` | Path org |
| GET | `/organizations/{id}/audit-logs` | Auth | `audit.read` | Path org |

### Documents, invoices and review

| Method | Path | Auth | Permission | Tenant scope |
|---|---|---|---|---|
| GET | `/organizations/{id}/documents` | Auth | `documents.read` | Path org |
| POST | `/organizations/{id}/documents` | Auth | `documents.upload` + upload rate limit | Path org |
| GET | `/documents/{id}` | Auth | `documents.read` via document context | Document org |
| DELETE | `/documents/{id}` | Auth | `documents.delete`; CSRF; tombstone plus retryable cleanup; audit | Document org |
| GET | `/documents/{id}/content` | Auth | `documents.read`; inline preview option | Document org |
| POST | `/documents/{id}/download-url` | Auth | `documents.read` before URL generation | Document org |
| GET | `/documents/{id}/extractions` | Auth | `documents.read` | Document org |
| GET | `/documents/{id}/validation` | Auth | `documents.read` | Document org |
| POST | `/documents/{id}/revalidate` | Auth | `documents.process` | Document org |
| GET | `/documents/{id}/invoice` | Auth | `documents.read` | Document org |
| PATCH | `/documents/{id}/invoice` | Auth | `documents.edit`; row lock + version | Document org |
| POST | `/documents/{id}/process` | Auth | `documents.process` | Document org |
| POST | `/documents/{id}/retry` | Auth | `documents.process` | Document org |
| POST | `/documents/{id}/submit-for-approval` | Auth | `documents.submit` + version | Document org |
| POST | `/documents/{id}/approve` | Auth | `documents.decide` + version | Document org |
| POST | `/documents/{id}/reject` | Auth | `documents.decide` + version | Document org |

### Automation

| Method | Path | Auth | Permission / protection | Tenant scope |
|---|---|---|---|---|
| GET | `/organizations/{id}/integrations` | Auth | `integrations.read` | Path org |
| POST | `/organizations/{id}/integrations` | Auth | `integrations.manage` | Path org |
| GET | `/organizations/{id}/integrations/{integration_id}` | Auth | `integrations.read`; integration scoped to org | Path org |
| PATCH | `/organizations/{id}/integrations/{integration_id}` | Auth | `integrations.manage` | Path org |
| POST | `/organizations/{id}/integrations/{integration_id}/test` | Auth | `integrations.manage`; outbound URL policy | Path org |
| GET | `/organizations/{id}/automation/executions` | Auth | `integrations.read` | Path org |
| GET | `/organizations/{id}/automation/executions/{execution_id}` | Auth | `integrations.read` | Path org |
| POST | `/organizations/{id}/automation/executions/{execution_id}/retry` | Auth | `integrations.manage`; failure state + audit | Path org |
| POST | `/automation/callbacks/n8n` | HMAC | Signature + ±300 s timestamp; no browser session/CSRF | Execution/event/integration cross-check |

## Tenant-isolation review

| Control | Status |
|---|---|
| Organization id resolved from path, not trusted body | Yes |
| Membership role checked on every org-scoped route | Yes |
| Document routes resolve document then check membership | Yes |
| Cross-org resources return `404` | Yes (41-case matrix in `test_tenant_isolation.py`) |
| Integration/execution queries scoped by organization | Yes |
| Callback verifies execution ↔ event ↔ integration organization | Yes |
| Foreign ids used with the caller's own organization path | Denied with `404` by resource-level scoping |
| Same-org insufficient roles | Denied with `403` for viewer, reviewer and approver matrices |
| PostgreSQL RLS | Not implemented; residual risk |
| Object storage keys are random and private | Yes; production R2 required |

## Files, uploads and provider handling

- Upload validation: extension, declared MIME, magic bytes, size, pages; checksum stored.
- Original files are private; no storage key is returned; downloads are authorized.
- Raw AI provider responses are not stored; only normalized invoice fields and sanitized run
  metadata.
- PyMuPDF is AGPL/commercial licensing-sensitive and runs in a worker thread, not a sandbox.
- Malware scanning, parser isolation and image-dimension limits are not implemented; they block a
  public arbitrary-upload demo.

## Secrets and encryption

| Secret | Storage |
|---|---|
| Session token | Opaque random; server-side hash; HttpOnly cookie |
| CSRF token | Readable double-submit cookie |
| Password | Argon2id hash |
| Integration signing secret | AES-256-GCM ciphertext; key from environment |
| Database/provider keys | Environment; `.env` git-ignored |
| Callback secret | Reuses integration signing secret (no separate secret yet) |

- API responses expose only masked webhook paths and fixed secret indicators.
- `httpx` request logging is suppressed to avoid webhook path leakage.
- The n8n verification workflow accepts an optional previous signing secret during rotation. API-side
  integration-secret rotation/rewrap, rotation scheduling and a separate callback secret are not
  implemented.

## Logging and error handling

- Structured JSON logs use an allowlisted extra-field set.
- Client errors use stable codes/messages; no stack traces, SQL, provider secrets or document text.
- Callback summaries are allowlisted and truncated.
- Residual risk: operational logs may still contain request paths (not secret in current routes);
  n8n/provider logs are outside this repository’s control.

## Demo safety

- `DEMO_MODE` creates an isolated demo user and organization per session with a one-hour expiry by
  default.
- Three prepared fictional invoices are seeded: clean, missing invoice number and arithmetic
  discrepancy.
- Demo uploads, extra organizations, live processing, integration management and fixture deletion
  are blocked in the API, not only hidden in the UI.
- Approval creates a simulated workflow success; the outbox dispatcher never opens an HTTP request
  for a demo organization.
- Demo action quotas cover revalidation, review and approvals. Demo creation is IP rate-limited.
- Expired demo organizations, users, sessions, database rows and stored objects are removed by the
  worker cleanup loop.
- No real email, payment or accounting calls are configured.

## Verification evidence

Security-relevant automated coverage:

| Area | Test files |
|---|---|
| Auth, CSRF, sessions, rate limits | `test_auth.py`, `test_errors.py`, `test_permissions.py`; browser session lifecycle in `e2e/session-lifecycle.spec.ts` |
| Cross-tenant documents/downloads | `test_uploads.py`, `test_document_reads.py` |
| Cross-tenant/IDOR matrix (all current routes, mixed paths, lists, roles, callback) | `test_tenant_isolation.py` |
| Demo isolation, quotas, expiry, cleanup and simulated automation | `test_demo.py` |
| Validation/invoice/review authorization | `test_validation_routes.py`, `test_invoice_routes.py`, `test_review_routes.py` |
| Integrations/executions | `test_integration_routes.py`, `test_execution_history_routes.py` |
| Webhook failures/replay/approval immutability | `test_outbox_dispatcher.py`, `test_workflow_callbacks.py`, `test_failure_scenarios.py` |
| AI extraction evaluation harness | `test_evaluation.py`; `evaluation/` fixtures and mock run |
| Dependency and secret scanning | `pip-audit`, `npm audit`, `test_secret_scan.py`, `scripts/secret_scan.py` |
| Document deletion, retention and cascade behaviour | `test_document_deletion.py` |
| n8n signature/dedup logic | `n8n/tests/*.test.mjs` (currently a local test command, not a CI gate) |
| Browser end-to-end flows | `e2e/*.spec.ts`, `playwright.config.ts` |

Run:

```bash
cd apps/api && uv run pytest
cd ../.. && npm test && npm run test:n8n
```

## Residual risks blocking public deployment

1. No malware scanning/parser isolation for arbitrary uploads.
2. Fixed-window rate-limit boundary bursts and trusted-proxy IP handling.
3. Demo cleanup is periodic; cleanup failures are logged but not alerted.
4. No organization/account self-service deletion, automatic audit pruning or configured production privacy contact.
5. No encrypted backups/restore drill.
6. DNS-rebinding/SSRF hardening for integration URLs.
7. API-side integration-secret rotation/rewrap; n8n-side previous-secret verification overlap exists.
8. No automated dependency-update bot, SBOM/container scanning or git-history secret scan.
9. No live AI accuracy or red-team result; only mock harness validation exists.

## Review sign-off

| Review item | Reviewer | Date | Result |
|---|---|---|---|
| Threat model and controls | Implementation agent | 2026-12-10 | Complete |
| Route-by-route authorization review | Implementation agent | 2026-12-10 | Complete |
| Cross-tenant test evidence review | Implementation agent | 2026-12-10 | Complete: 41-case matrix across all current routes |
| Demo isolation and cleanup review | Implementation agent | 2026-12-11 | Complete: isolated sessions, quotas, blocked actions, simulated automation and cleanup tests |
| AI evaluation harness review | Implementation agent | 2026-12-11 | Complete: 60 synthetic fixtures, mock CI run and versioned results; no live accuracy claim |
| Browser E2E review | Implementation agent | 2026-12-18 | Complete: 15 Playwright tests including organization switching, session lifecycle, cross-tenant denial and demo expiry (latest local run passed) |
| Dependency and secret scan review | Implementation agent | 2026-12-11 | Complete: no known vulnerabilities or tracked-file secrets; CI gates added |
| Retention, deletion and privacy review | Implementation agent | 2026-12-11 | Complete: document deletion, optional retention cleanup, retention policy and privacy notice; organization deletion remains future work |
| Product-owner security acceptance | Pending | — | Required before any public deployment |

This sign-off covers engineering review of the current code only. It does not replace a penetration
test, legal/privacy review or production security assessment.
