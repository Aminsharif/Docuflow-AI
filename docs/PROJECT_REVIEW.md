# DocuFlow AI — Professional Readiness Review

**Reviewed:** 18 December 2026  
**Revision:** `ec0e50d` on `main` — 46 commits, 403 tracked files  
**Type:** Point-in-time code, configuration, CI and repository review  
**Limits:** Read-only code review plus the public GitHub page and latest hosted CI run. No penetration test, legal review or production deployment was performed.

## Verdict

DocuFlow AI has a stronger engineering foundation than most early-stage "AI invoice automation"
projects. The separation of AI extraction from deterministic validation and human approval is
sound, tenant scoping is taken seriously, the security documentation is candid, and the repository
has real tests, lockfiles, generated API types, migrations and a working local stack.

It is not yet a professional, client-ready project — either as a public showcase or as a pilot
system. The gap is execution and trust, not architecture. The hosted E2E pipeline is red, normal
organization switching can write data into the wrong tenant, session logout is broken in a common
path, the published status documents contradict the code, and a public repository has no license or
basic trust surface. Before real invoice data, there are also material correctness and security
gaps in job processing, workflow callbacks, deletion, SSRF protection, rate-limit identity and
auditability.

| Goal | Readiness | Why |
|---|---|---|
| Credible public showcase / portfolio project | **Close, but blocked** | Red CI, stale README/status docs, missing license and project policies, two high-impact UX bugs on the core tenant switch path |
| Internal demo with fictional data | **Workable after a short fix sprint** | The main flow is present; the defects above undermine a polished demonstration |
| Pilot with real customer invoices | **Not ready** | Workflow reliability, SSRF, malware-scanning, audit coverage and access-control gaps must be closed first |
| Production / commercial service | **Not started** | Production images, deployment, backups, monitoring, spend caps, live-AI validation and most Phase 6 work are outstanding |

## Scorecard

| Area | Rating | Assessment |
|---|---|---|
| Product completeness | Amber–Red | Upload → extraction → validation → review → approval → automation exists, but approval assignment/history, usage metering, retention decisions and several "complete" claims are unfinished |
| Engineering foundation | Green | Clear boundaries, typed API client, migrations, locked dependencies, structured errors, transaction-aware approvals and an honest threat model |
| Correctness and reliability | Amber–Red | Multiple jobs can process the same document; late callbacks can suppress a retry; deletion removes the file before the database commits |
| Security | Amber | Good baseline controls, but SSRF, trusted-proxy identity, invite abuse, malware/parser isolation and audit gaps block real-customer use |
| Testing and CI | Red | Local Backend, Frontend and API-contract checks pass, but the hosted E2E job is failing on `main`; Prettier and n8n tests are not gated consistently |
| UX and accessibility | Amber | Good primitives and some real a11y work; missing confirmations, error boundaries, focus/field error linkage, labels and live status announcements |
| Documentation | Amber–Red | Unusually broad and well-intentioned, but internally contradictory and stale in many places |
| Release and operations | Red | Only development Dockerfiles, no deployment pipeline, no backup/restore drill, no metrics or alerting, no version tags or changelog |
| Public-repository governance | Red | No license, security policy, contributing guide, issue/PR templates or CODEOWNERS |

Ratings are relative to a professional release baseline: **Green** = meets it, **Amber** = material
gaps, **Red** = blocker.

## What is already working well

- The product's safety principle — AI extracts, deterministic code validates, an authorized human
  approves — is carried through the schema, state machines, API and UI rather than only stated in
  marketing.
- Organization-scoped authorization is consistently enforced with membership dependencies and 404
  responses for foreign resources. The tenant-isolation test matrix is substantially broader than
  typical for a project at this stage.
- Password hashing, hashed opaque sessions, CSRF double-submit protection, session revocation,
  encrypted integration secrets, HMAC-signed outbox delivery and callback verification are all real
  implementations with tests.
- Approval decisions, audit entries and outbox events are committed atomically under row locks.
  The approval-concurrency test demonstrates the intended single-winner behavior.
- Upload validation checks extension, declared MIME, magic bytes, size and page count; object keys
  are random and traversal-checked; downloads set safe response headers.
- Logs use an allowlist and the security threat model explicitly lists residual risk. That candor
  is a strength; the problem is inconsistency and unfinished follow-through, not a lack of care.
- The mock evaluation harness, n8n workflow verification tests, API-contract drift check, secret
  scanner, dependency audits and Compose development stack show the right instincts.

## Priority 0 — Fix before presenting the project as professional

### P0-1. Hosted CI is red, and the E2E failure is reproducible

The latest hosted run on `main` ([run 49110240489](https://github.com/Aminsharif/Docuflow-AI/actions/runs/49110240489))
failed in the **E2E** job; Backend, Frontend and API contract passed. The README still displays a
CI badge, and `docs/testing/CI.md:85-86` claims the workflow has not run on GitHub — both are now
misleading.

I reproduced the failure locally with `npx playwright test e2e/failures.spec.ts`:

- "processing failure is shown and retry returns the document to review" passed.
- "automation failure can be retried from execution history" failed after retrying, because the
  execution stayed `failed` instead of becoming `running`.
- In the test database the integration was left at `status=error` with
  `last_test_error="Endpoint returned HTTP 400."`.

Root cause: commit `ec0e50d` changed connection tests to send a signed `integration.test` probe
(`apps/api/app/services/integrations.py:131-190`). The E2E stub `/webhook-fail-once`
(`apps/api/scripts/mock_openai_e2e.py:93-103`) treats the first *signed* POST as the one-shot
business failure. The connection test consumes that failure, marks the integration erroneous, and
the later approval has no active integration to dispatch to.

This is a test/fixture coupling regression rather than a reason to revert signed test probes, but it
must be fixed for CI to be green:

- Make the stub fail only the first signed **business** event, or use separate URLs for the
  connection test and the failing business endpoint.
- Assert in `testIntegration` that the integration becomes `active`; a connection test that
  silently leaves the integration in `error` should fail immediately.
- Add this flow to a regression test so future probe changes cannot break automation retries.
- Make CI required on `main`, update `docs/testing/CI.md`, and keep the README badge accurate.

### P0-2. Organization switching can write data into the wrong tenant

Two independent UI-state defects can cause routine, non-malicious cross-organization writes:

- The document uploader is rendered without a key or reset when the active organization changes
  (`apps/web/app/(app)/documents/page.tsx:181-188`). Its queued files survive the switch, while
  upload uses the current `organizationId` at click time (`apps/web/components/documents/upload-documents.tsx`).
  Files queued in Org A can therefore be uploaded to Org B after a switch.
- Organization settings use uncontrolled `defaultValue` inputs
  (`apps/web/app/(app)/settings/organization/page.tsx:75-101`) while save targets the current
  organization. After switching, the form can still contain Org A's values and write them into
  Org B.

Related state leaks compound the problem: pagination offsets and filters on documents, approvals,
activity and executions are not reset when the organization changes. The visible result can be
pages such as "Showing 21–3 of 3" and stale rows from the previous tenant.

**Fix:** key tenant-scoped components by `current.id` (or reset state in an effect), make all
organization forms controlled and reset on change, abort in-flight requests on switch, and add
browser tests that switch organizations while state is queued or dirty. This is the single most
important tenant-correctness issue in the UI.

### P0-3. Sign-out and session expiry are broken in normal use

- "Sign out of all sessions" always fails in the standard flow. The page calls `logoutAll()` and
  then `logout()` (`apps/web/app/(app)/settings/security/page.tsx:26-37`). The API's `logout-all`
  revokes every session including the current one and clears cookies
  (`apps/api/app/api/v1/routes/auth.py:271-286`), so the subsequent `/auth/logout` returns 401.
  The UI displays an error while remaining in the signed-in shell.
- An expired session has no global recovery path. The API client throws 401s unchanged
  (`packages/api-client/src/client.ts:380-388`) and the shell only guards initial session loading
  (`apps/web/components/layout/app-shell.tsx:294-298`). After the session or demo TTL expires,
  actions fail and even the Log out button fails; the user needs a hard reload, and the original
  destination is lost.

**Fix:** after `logoutAll`, clear local session state and navigate to `/login` without calling
logout again. Treat 401 from logout as local success. Add central 401 handling that clears session
state and redirects to `/login?next=…`. Test both normal logout and expiry without a reload.

### P0-4. The public status story contradicts the tracked state

A professional reader cannot tell what is actually finished. Examples:

- `README.md:15-20` describes Phases 0–5 as complete with five named gaps, but
  `docs/RECOVERY_PLAN.md:176` still records approval assignment/history as **Pending** and
  `:179` records deletion UX/soft delete as **Partial**; there are no progress entries for R3.1–R3.7.
- Four deliverables named by R3.6 do not exist: `docs/PRD.md`, `docs/ARCHITECTURE.md`,
  `docs/API_GUIDE.md` and `docs/TEST_PLAN.md`.
- `README.md:83-84` says only `docs/`, `apps/api/`, `apps/web/` and `packages/api-client/` exist,
  although `n8n/`, `e2e/` and `infrastructure/` are tracked. `README.md:176` still calls the worker
  a placeholder.
- `docs/testing/E2E.md:36-44` says the upload, automation, execution-history and integration screens
  do not exist; they do. Its "7 passed" result understates the current 8 cases.
- `docs/architecture/FRONTEND.md:162-168` repeats the stale "no upload UI / automation disabled"
  limitations. `docs/security/PRIVACY_NOTICE.md:47` says an email provider is not implemented, but
  SMTP is implemented.
- `docs/testing/CI.md:85-86` says the workflow has not run on GitHub, while public runs exist and
  include failures.

**Fix:** create one authoritative status section and update it in the same change as the code.
Either remove the unverified claims or link every residual task with an owner and status. Do not
mark a phase complete while its exit-gate items remain pending.

### P0-5. A public repository lacks the basic legal and trust surface

`github.com/Aminsharif/Docuflow-AI` is publicly reachable. There is no `LICENSE`,
`CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, root `SECURITY.md`, `CODEOWNERS`, issue/PR templates, or
Dependabot configuration. `README.md:263-265` states that no license has been chosen.

For a public project this is a real decision, not a footnote: without a license the default is
all-rights-reserved, which makes reuse and contribution legally ambiguous. If the repository is
meant to remain proprietary, state that explicitly; if it is meant to be open source, add a license
that is compatible with the dependency set. Separately, the AGPL/commercial licensing sensitivity
of PyMuPDF is acknowledged (`docs/security/SECURITY.md:171`) but not resolved; that should be a
recorded legal decision before commercial distribution.

**Fix:** choose and add a license or a clear proprietary notice; add a root security policy with a
monitored private reporting channel; add contribution, support and disclosure guidance; add PR/issue
templates and CODEOWNERS if others will contribute. Record the PyMuPDF decision.

## Priority 1 — Fix before processing real customer invoices

### P1-1. Processing can duplicate work and lose terminal failures

The retry route checks only the document status and enqueues a new job
(`apps/api/app/api/v1/routes/documents.py:282-306`). A retryable extraction failure marks the
document `FAILED` while the queue still has a pending retry; a user retry in that window (or two
concurrent retries) adds another job. Processing then accepts a document already in `PROCESSING`
(`apps/api/app/services/processing.py:162-186`), so multiple workers can extract the same document,
producing duplicate billable AI calls and conflicting writes.

The 300-second job lease has no heartbeat while OCR can make up to 25 sequential provider calls
with a 120-second timeout each. After lease expiry another worker can reclaim and rerun the job.
Worse, when retries are exhausted the queue marks the job failed
(`apps/api/app/jobs/queue.py:227-246`) without emitting the promised
`document.processing_failed` event, which is only written for immediately non-retryable failures
(`apps/api/app/services/processing.py:193-222`). A crashed worker can leave a document stuck in
`PROCESSING` with no retry path.

**Fix:** enforce one active job per document (database constraint/advisory lock plus a document row
lock), reuse an existing pending job from the retry endpoint, add lease renewal and a fencing check
on commit, and emit a terminal failure event from the queue when retries are exhausted or a lease
is lost.

### P1-2. Automation is not attempt-safe

The callback handler accepts a delayed terminal callback from an earlier attempt and can mark a
retried execution terminal before the new delivery runs. The outbox then treats the terminal
execution as already handled and marks the event dispatched without sending
(`apps/api/app/services/callbacks.py:111-135`, `apps/api/app/services/outbox.py:275-285` and
`:334-347`). Callback payloads carry no attempt or dispatch identity. Running executions that never
call back also remain `running` forever; only a callback can produce `timed_out`, and manual retry
only accepts `failed`/`timed_out`.

There is also a product limitation worth making explicit: a successful integration test disables
other active integrations, and the n8n README confirms only one active URL is supported. That is
acceptable for a single sandbox workflow, but not for a professional multi-workflow automation
offering.

**Fix:** include a signed attempt/dispatch identifier and reject stale attempt callbacks; reject
callbacks while an execution is `retry_scheduled` except for the current attempt; add a timeout and
reconciliation loop for stale in-flight executions; document and test the single-active-integration
rule or support per-event routing.

### P1-3. Deletion can lose the file before the database knows

`DocumentDeletionService` deletes the stored object before deleting database rows and committing
(`apps/api/app/services/retention.py:36-83`). If the commit fails or the process dies, the document
record remains with missing content and no retry record. Deleting a document in any state also
removes pending outbox/job rows, silently cancelling live automation without worker coordination.
Demo cleanup follows the same object-first pattern.

**Fix:** make deletion two-phase: commit a deleting/tombstoned state and cancel queued work
transactionally, then remove the object through a retryable cleanup job, then finalize the record.
Do not delete a running job out from under a worker; mark it cancelled so the worker can fence it.

### P1-4. Security is not yet deployment-grade for untrusted tenants

The following are material before public, unrestricted use:

- **SSRF:** `IntegrationService._validate_url`
  (`apps/api/app/services/integrations.py:259-290`) rejects only literal non-global IPs in
  production. Hostnames are never resolved and pinned, so private addresses and DNS rebinding are
  possible. The outbox dispatcher needs the same outbound policy. Require an allowlist or resolve,
  validate and connect to the validated answer.
- **Trusted-proxy identity:** rate-limit keys use `request.client.host`
  (`apps/api/app/api/v1/routes/auth.py:42-43`). The documented Next.js proxy means the API sees the
  proxy's address; registration, verification, password reset and demo limits then become shared
  per-proxy buckets. With the web rewrite in front, all users can exhaust the same registration
  limit. Configure trusted proxy headers securely and use IP-wide and account-wide limits.
- **Invitations and unverified accounts:** invitation creation has no rate limiter
  (`apps/api/app/api/v1/routes/organizations.py:315` and following), and registration does not
  require email verification before the account can invite or use the product. This is an email
  relay and abuse vector after signup.
- **Password hashing on the event loop:** Argon2 verification and dummy-hash checking run
  synchronously inside async request handling, giving an unauthenticated CPU-exhaustion lever.
  Run them in a bounded thread pool and add IP-wide login throttling.
- **File safety:** there is no malware scanner, parser sandbox, image-dimension limit or request-body
  limit. Upload size checks happen after multipart parsing/spooling, and the callback reads the full
  body. These are acknowledged residual risks, but they block arbitrary public uploads.
- **Secret scanning history:** the repository scanner checks tracked files, not git history.

**Fix:** complete the SSRF/proxy/rate-limit/body-limit/malware work and document any accepted risk
with an owner and review date. Do not expose the upload/demo entry to untrusted users until parser
and malware handling are decided.

### P1-5. Financial actions need confirmation, audit and role safeguards

- Approve and reject fire immediately from both the detail view and approvals queue with no
  confirmation, while delete and member removal do use confirmation dialogs. There is no undo.
- The approvals queue renders decision controls even for approved/rejected items selected by its
  filters, so users can click actions that must fail.
- A conflict on a decision shows an error but does not refresh the queue, despite the architecture
  documentation claiming it does; a stale card remains visible.
- The queue clears a user's comment immediately, even if the decision fails.
- Audit records exist for uploads, edits, decisions and deletions, but role changes, invitations,
  integration changes/tests, login/logout and callback-driven execution changes are not audited.
- There is no separation-of-duties rule preventing the same person from submitting and approving.

For a financial workflow, the audit/confirmation gap undermines the product's central promise. The
currently open R2.7 task (approval assignment/history) compounds it.

**Fix:** accessible confirmation dialogs with invoice identity and amount; clear only on success;
refresh on version conflicts; render actions only for pending items; write audit records for every
security-relevant mutation in the same transaction; decide and document a separation-of-duties
policy. Complete approval assignment/history or remove it from "complete" claims.

### P1-6. UI and accessibility are close but not client-grade

There are no App Router `error.tsx`, `global-error.tsx` or `not-found.tsx` files, so a rendering
failure or unknown URL falls back to Next's generic screen. Card titles always render `h3`, producing
heading-level gaps; the auth layout hides its only `h1` on mobile. Successful actions are announced
with assertive `role="alert"` rather than a status region. Form validation is summarized globally
rather than tied to fields with `aria-invalid`/`aria-describedby`; 422 details from the API are
discarded by the client. Table captions and loading/success announcements are missing on several
screens. The invoice editor has no dirty-state warning or save success announcement.

**Fix:** add branded error and 404 boundaries, correct heading levels, wire field-level errors and
focus management, add live regions, close the contrast gap in the muted badge, use
`role="status"` for success, and add page-level tests for organization switching, session expiry,
approval failures and keyboard/mobile flows. An automated axe pass should be part of the browser
suite.

### P1-7. Environment and onboarding instructions are not yet trustworthy

- `.env.example` defines `OUTBOX_MAX_ATTEMPTS` twice with conflicting values 5 and 8
  (`:65`, `:98`), while the application default is 5.
- `INTEGRATION_SECRET_KEY` (`:96`) is unused; the app reads `INTEGRATION_ENCRYPTION_KEY` (`:62`).
- `N8N_WEBHOOK_URL`, `N8N_WEBHOOK_SECRET`, `WEBHOOK_REPLAY_WINDOW_SECONDS` and `EMAIL_API_KEY`
  have no application references.
- The Compose quick start asks for `POSTGRES_PASSWORD` and `APP_SECRET_KEY`, but
  `.env.compose.example` leaves `INTEGRATION_ENCRYPTION_KEY` blank; following it makes integration
  setup return 503 "encryption not configured".
- The README/LOCAL_DEVELOPMENT use `npm install` and `uv sync`, while CI uses `npm ci` and
  `uv sync --frozen`; `make install` is described as "locked" but is not frozen. The documented uv
  version is "latest" while CI pins 0.13.13.

**Fix:** make `.env.example` the single validated template, delete dead/duplicate keys, add a test
that compares template keys to `Settings`, document the integration key explicitly, use frozen
installs everywhere, pin uv, and add a single bootstrap target/script.

## Priority 2 — Production and commercial readiness

These are largely acknowledged as Phase 6/product debt, but they remain what separates a strong
prototype from a professional SaaS:

- **Delivery:** add multi-stage, non-root production images for API and web, pin base/action
  digests, build and scan images in CI, and document a staged deployment. Only `Dockerfile.dev`
  files exist today and both run as root; Compose starts uvicorn with `--reload`.
- **Operations:** add backups and a tested restore procedure, monitoring/metrics, alerting for
  failed queue work and demo cleanup, spend/usage caps before live AI, and incident/secret-rotation
  runbooks.
- **Validation:** no live OpenAI run or accuracy/latency/cost record exists. Do not present
  accuracy or automation claims until measured. The mock harness is useful but not evidence of
  production quality.
- **Release engineering:** no tags, changelog, release workflow or single version source; version
  `0.1.0` is duplicated across manifests. Add semantic versioning, a changelog, a release workflow
  and a required-check policy.
- **CI depth:** `npm run test:n8n` is not a CI gate, Prettier is not checked, there is no coverage
  reporting/JUnit output, and Playwright artifacts are uploaded only on failure. Add these, pin
  actions to immutable SHAs and configure dependency updates.
- **Product scope:** approval assignment/history, usage metering, retention/soft-delete decision,
  account/organization deletion, ownership transfer, MFA/SSO and multi-integration routing are not
  implemented or not finished. Some are acceptable v1 exclusions, but they must be explicit and
  consistent with the status story.
- **Legal/privacy:** the privacy notice is a draft with placeholder contact details; processor
  terms, DPA/subprocessor list, retention schedule and jurisdiction-specific obligations need a
  real owner before public use.

## Recommended sequence

| Wave | Time (indicative, one experienced engineer) | Scope | Exit criterion |
|---|---|---|---|
| **1 — Truth and trust** | 2–4 days | Fix the E2E stub/test coupling, make `main` green, update README/status docs and CI.md, fix org-switch state, fix logout/session expiry, add license/security/contributing/templates, clean `.env.example`, gate n8n tests and Prettier | Green required CI; switching-organizations and session-expiry browser tests; no known false "complete" claims; public repo has a clear legal/security posture |
| **2 — Pilot hardening** | 2–4 weeks | Single-flight jobs and lease renewal; terminal failure events; attempt-safe callbacks and timeouts; two-phase deletion; SSRF/proxy/rate-limit/verification/body-limit work; audit coverage; confirmation dialogs and separation-of-duties decision; error boundaries and a11y; concurrency tests | No known P1 item; security residual risks have owners and expiry dates; a pilot runbook exists |
| **3 — Production readiness** | 4–8+ weeks | Production images and staging deployment; backups with a restore drill; metrics/alerts; spend caps; live-AI evaluation; incident and operational runbooks; release tags/changelog; remaining product/legal work | Restore and incident drills pass; live AI run documented; deployment is repeatable without manual database surgery; operational ownership is explicit |

Do not expand product scope while CI is red or the two organization-switch defects remain open.
Those two things are more damaging to credibility than any missing feature.

## Definition of done for a professional v1

1. `main` CI is green and required; the badge and CI documentation reflect reality.
2. One authoritative status document lists every completed and open item, with links to tests or
   acceptance evidence.
3. Switching organizations cannot produce stale pages, stale forms or cross-tenant writes.
4. Logout, logout-all, expired sessions and deep-link redirects work without a hard reload.
5. No open P0/P1 defect; any accepted security residual has an owner, rationale and review date.
6. The public repository states its license, security-reporting channel and contribution policy.
7. A release is tagged with a changelog; production images and a restore procedure exist.
8. Accessibility, mobile and conflict-path browser tests run in CI, not only unit tests.
9. Live-AI claims are backed by a recorded evaluation; deployed claims are backed by a deployment.
10. The privacy notice, processor list, retention policy and support contact are owned and current.

## Verification performed

| Check | Result |
|---|---|
| Hosted CI, latest `main` run 49110240489 | Backend, Frontend and API contract passed; **E2E failed** |
| Backend pytest (full suite, elevated for temp/cache access) | **Passed** |
| Web Vitest | **32/32 passed** |
| API-client Vitest | **17/17 passed** |
| TypeScript: web, API client, E2E | **Passed** |
| ESLint | **Passed** |
| Ruff lint and format check | **Passed** |
| n8n Node tests | **20/20 passed** (but not run by CI) |
| Prettier check | **26 files not formatted** |
| Playwright `e2e/failures.spec.ts` | **1 passed, 1 failed** — reproduced the hosted E2E failure; test-database integration was `error` with HTTP 400 from the connection probe |
| Repository cleanliness | `git status` clean before this report; only this report added |

The local backend suite initially hit sandbox permission errors for temporary directories; the
successful run was performed with wider test access. Local mypy hit an `INTERNAL ERROR` in the
installed mypy 2.4.1, so I did not use its result; the hosted Backend job passed mypy. No live AI
call, malware scan, deployment or production data was involved in this review.
