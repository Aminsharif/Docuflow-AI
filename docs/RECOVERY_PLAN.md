# DocuFlow AI — Recovery Plan (Phases 1–5)

| Field | Value |
|---|---|
| Date | 2026-12-11 |
| Status | Approved for execution |
| Baseline | `docs/MASTER_PLAN.md` v1.0 and the Phase 1–5 gap report |
| Scope | Phases 1–5 only; Phase 6 deployment remains gated |

## Goal

Close the gaps found in the audit so Release 1 is usable end-to-end from the browser:

```text
upload -> extraction -> validation -> review/edit -> approve/reject
       -> signed automation -> execution history + audit
```

## Recovery principles

1. **UI-first for the demo-critical path.** The backend is mostly present; the browser
   experience is the blocker.
2. **Do not claim completion until the flow runs end-to-end.** Live AI, email and n8n remain
   unverified until actually exercised.
3. **Keep the master-plan safety rules:** org-scoped authorization, decimal money, atomic
   approval + outbox, HMAC webhooks, and no secrets in responses or logs.
4. **Every new endpoint gets tests** for the happy path, authorization and tenant isolation.
5. **No fake data or metrics** in dashboard or demo UI.
6. **Small, reviewable changes**, one task at a time.

## Sprint 1 — Core workflow visible and usable (6–7 days)

| ID | Task | Depends | Estimate | Acceptance |
|---|---|---|---|---|
| R1.1 | Environment verification: run gates, start worker, configure a real `OPENAI_API_KEY`, process one sample invoice | — | 0.5 d | One real extraction run reaches `review_required`, or the blocker is recorded honestly |
| R1.2 | Upload client support: `documents.upload` with `FormData` and CSRF | — | 0.5 d | Client uploads PDF/JPG/PNG; typed response; client test |
| R1.3 | Upload UI on `/documents`: picker or drag/drop, multi-select, progress, errors, retry | R1.2 | 1.5 d | Browser upload works; queued documents appear; actionable errors; RTL tests |
| R1.4 | Documents list completion: search, status/date filters, pagination, upload action, vendor/invoice/date/total columns | R1.3 | 1.5 d | Search by vendor/invoice/filename; pagination works; invoice columns populated |
| R1.5 | Dashboard completion: summary endpoint + counts, recent activity, date filter | — | 1 d | Counts come from the database; empty/loading/error states; API tests |
| R1.6 | Enable Automation/Settings navigation and remove “Soon” placeholders | R1.7 | 0.25 d | Navigation reflects real routes |
| R1.7 | Automation UI shell: integrations list/create/edit/test, execution list/detail, manual retry | — | 2 d | Owner/Admin configure n8n; permitted roles view executions; retry works |

**Sprint 1 exit gate:** a user can upload from the browser, see processing, review, approve,
and view an automation execution.

## Sprint 2 — Release 1 account, organization and approval scope (8–10 days)

| ID | Task | Depends | Estimate | Acceptance |
|---|---|---|---|---|
| R2.1 | Email adapter: `console` for dev plus one real provider; no secrets in logs | — | 1 d | Dev logs reset/verify links; provider configured by env; adapter tests |
| R2.2 | Email verification: token migration, send/verify endpoints, UI states, resend | R2.1 | 1.5 d | Single-use hashed token, expiry, generic responses, verified timestamp |
| R2.3 | Password reset: forgot/reset endpoints and `/forgot-password`; generic response | R2.1 | 1.5 d | Reset works, is rate-limited and does not leak account existence |
| R2.4 | Invitations: create/list/revoke/accept/expire, single-use hashed token | — | 2 d | Invite, accept, revoke/expire; cross-org denial tests |
| R2.5 | Member management: list, role change, remove, ownership safeguards | R2.4 | 1 d | Owner/Admin manage roles; last owner cannot be removed |
| R2.6 | Settings pages: profile, organization, members, security, notifications, `/help` | R2.2–R2.5 | 2 d | Routes exist; persisted where applicable; role-gated |
| R2.7 | Approvals completion: assigned reviewer/approver plus per-document decision history | — | 1.5 d | Assignment stored/filterable; history visible; tests |
| R2.8 | Backend gaps: upload idempotency, checksum duplicate detection, upload/edit audit, extraction run detail + pagination | — | 1.5 d | Duplicate upload handled clearly; audit rows written; run detail authorized |
| R2.9 | n8n WF-02/03/04 and webhook secret rotation overlap | R1.7 | 2 d | Workflows documented/importable; rotation supports overlap |
| R2.10 | Document deletion UX and soft-delete decision | — | 1 d | Authorized delete control; soft-delete plus retention purge, or an accepted ADR |

**Sprint 2 exit gate:** registration, verification, reset, membership, settings and automation
configuration are usable without API-only workarounds.

## Sprint 3 — Hardening, QA and truthful completion (5–7 days)

| ID | Task | Depends | Estimate | Acceptance |
|---|---|---|---|---|
| R3.1 | Usage metering: uploads, processing runs, AI calls; budget thresholds and warnings | R1.1 | 1.5 d | Atomic per-org counters, configurable caps, no fabricated spend |
| R3.2 | Demo analytics: sessions, fixture use, review/approval actions without personal data | — | 0.5 d | Queryable counters; retention respected |
| R3.3 | Full browser E2E: upload → process → review → edit → approve → execution; reject; failure/retry | R1.3, R1.7, R2.9 | 2 d | Playwright drives the UI for the core flow |
| R3.4 | Accessibility and responsive tests: keyboard, labels, focus, viewports | R2.6 | 1 d | Automated checks; critical screens pass |
| R3.5 | Live AI evaluation: real provider run with accuracy, latency, cost and limitations | R1.1 | 0.5 d | Results committed; no claims beyond measured data |
| R3.6 | Documentation deliverables: PRD, ARCHITECTURE, API_GUIDE, TEST_PLAN; update README/status | — | 1 d | Master-plan-named docs exist and match reality |
| R3.7 | Optional hardening: malware scanner interface, field-level extraction evidence/confidence | — | 1–2 d | Pluggable and disabled by default if no provider; schema supports evidence |

**Sprint 3 exit gate:** security tests, E2E and quality gates pass; documentation states what is
verified and what is not.

## Dependency order

```text
R1.1 provider/worker smoke
R1.2 -> R1.3 -> R1.4
R1.5 dashboard API/UI
R1.7 automation UI ------------------+
R2.1 -> R2.2 -> R2.6                |
R2.1 -> R2.3 -> R2.6                |
R2.4 -> R2.5 -> R2.6                |
R2.7 approvals                       |
R2.8 backend gaps                    |
R2.9 n8n workflows <----------------+
R2.10 deletion
R3.1-R3.7 QA/docs
```

Parallelisable: dashboard (R1.5), auth/email (R2.1–R2.3), invitations/members (R2.4–R2.5),
approvals (R2.7), n8n (R2.9).

## Decisions required before coding

1. **Live AI provider:** confirm the OpenAI key/model and a monthly cap. Without this,
   R1.1/R3.5 cannot pass.
2. **Email provider:** choose SMTP or an HTTP provider; use the `console` adapter in dev until
   credentials exist.
3. **n8n test target:** local mock server for automated tests; a real sandbox URL only for
   manual verification.
4. **Approval assignment semantics:** individual assignment fields (assumed) or any eligible
   approver.
5. **Deletion model:** soft-delete (recommended) or document the existing hard delete as an
   accepted ADR deviation.

## Quality gates per sprint

```bash
cd apps/api
uv run ruff check .
uv run ruff format --check .
uv run mypy app
uv run pytest

cd ../..
npm run lint --workspaces --if-present
npm run typecheck --workspaces --if-present
npm run test --workspaces --if-present
npx playwright test

cd apps/api
uv run alembic upgrade head
```

Plus: no secrets in diffs, no raw document contents in logs, and tenant-isolation tests for
every new route.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| No live AI key or budget | Keep the mock path green; mark live verification blocked, not passed |
| Email provider unavailable | Ship the console adapter and provider interface; real provider later |
| Upload UI scope grows | Ship single-file first, then multi-select sequential uploads; no resumable upload |
| Assignment adds schema complexity | Nullable fields with “any eligible approver” fallback |
| n8n payload drift | Generate event examples from tests, version the envelope, document in `n8n/README.md` |
| Settings become a design project | Reuse existing Card/Input/Button patterns; minimal functional pages first |
| “Complete” claimed too early | Sprint gate requires a browser demonstration, not just unit tests |

## Definition of done

A task is complete only when:

1. The feature is reachable from the browser or intentionally documented as API-only.
2. Authorization and cross-tenant denial tests exist.
3. Migrations apply and downgrade cleanly.
4. Docs and `.env.example` are updated.
5. Lint, typecheck and relevant tests were actually run and reported.
6. No secrets, fake metrics or unverified accuracy claims were added.
7. Manual verification steps are provided.

## Progress log

Entries are dated snapshots: test counts and environment notes reflect the date shown. Open items
identified after those dates are recorded in later rows rather than silently rewritten.

| Date | Task | Status | Notes |
|---|---|---|---|
| 2026-12-11 | R1.1 Environment verification | Blocked (live AI) | Mocked processing tests pass; `.env` has no `OPENAI_API_KEY`, so a live extraction run and worker smoke test were not performed |
| 2026-12-11 | R1.2 Upload client support | Complete | `documents.upload` with `FormData`; client test |
| 2026-12-11 | R1.3 Upload UI | Complete | Multi-select, per-file status, retry, drag/drop; RTL tests |
| 2026-12-11 | R1.4 Documents list completion | Complete | Search, status/date filters, pagination, upload action, invoice columns; API + tests |
| 2026-12-11 | R1.5 Dashboard completion | Complete | Summary endpoint + counts/recent activity/date window; API + UI |
| 2026-12-11 | R1.6 Navigation | Complete | Automation route enabled |
| 2026-12-11 | R1.7 Automation UI shell | Complete | Integrations create/test/mask + execution history/retry pages |
| 2026-12-11 | Browser verification | Complete | New Playwright upload test passes; full E2E suite 8/8 after locator fix |
| 2026-12-11 | R2.1 Email adapter | Complete | `console` and SMTP senders, env configuration and adapter test |
| 2026-12-11 | R2.2 Email verification | Complete | Hashed single-use tokens, migration, verify/resend endpoints, page and tests |
| 2026-12-11 | R2.3 Password reset | Complete | Forgot/reset endpoints, rate limits, generic responses, pages, session revocation and tests |
| 2026-12-11 | R2.4 Invitations | Complete | Create/list/revoke/accept, hashed tokens, SMTP delivery, UI and tests |
| 2026-12-11 | R2.5 Member management | Complete | Role change/remove, owner protection and tests |
| 2026-12-11 | R2.6 Settings pages | Complete | Profile, organization, members, security, notifications, help; profile PATCH |
| 2026-12-11 | R2.7 Approval assignment/history | Pending | Assignment fields and per-document decision history not started |
| 2026-12-11 | R2.8 Backend gaps | Complete | Upload idempotency, checksum duplicate guard, upload/edit audit, extraction run detail/pagination |
| 2026-12-11 | R2.9 n8n WF-02–04 and rotation | Complete | WF-02 processing-failed event + workflow, WF-03 daily summary, WF-04 maintenance cleanup, previous-secret overlap verification and 18 n8n tests. One active integration URL still needs an n8n router to run WF-01 and WF-02 together. |
| 2026-12-11 | R2.10 Deletion UX / soft delete | Partial | Owner/Admin delete control added; deletion remains a hard delete pending an ADR |
| 2026-12-18 | R3.1 Usage metering | Not started | No per-organization usage counters, budget thresholds or spend warnings yet |
| 2026-12-18 | R3.2 Demo analytics | Not started | No demo-session or fixture-use analytics collection |
| 2026-12-18 | R3.3 Full browser E2E | Partial | Playwright now covers 15 flows, including upload, retries, organization switching and session lifecycle; some setup still uses the API, and a fully browser-driven approval-to-execution journey remains incomplete |
| 2026-12-18 | R3.4 Accessibility and responsive tests | Not started | No automated axe/keyboard/viewport gate in the browser suite |
| 2026-12-18 | R3.5 Live AI evaluation | Not started | No verified live-provider run, accuracy result or committed live evaluation report |
| 2026-12-18 | R3.6 Documentation deliverables | Partial | README/status truth cleanup and governance docs added; `docs/PRD.md`, `docs/ARCHITECTURE.md`, `docs/API_GUIDE.md` and `docs/TEST_PLAN.md` are still missing |
| 2026-12-18 | R3.7 Optional hardening | Not started | Malware-scanning interface and field-level extraction evidence/confidence remain unimplemented |
| 2026-12-18 | Review follow-up: E2E fixture decoupling | Complete | Signed `integration.test` probes no longer consume the E2E fail-once fixture; the connection-test helper asserts an active integration |
| 2026-12-18 | Review follow-up: organization switching | Complete | Tenant-scoped page subtree resets on organization change; browser tests cover queued uploads, settings, filters and pagination |
| 2026-12-18 | Review follow-up: session handling | Complete | Global 401 redirect with validated return path; logout-all is a single session-provider action; browser tests cover both |
| 2026-12-18 | Documentation and governance truth cleanup | Complete | README and status docs reconciled with the committed tree; LICENSE, security policy, contribution guide and GitHub templates added |

