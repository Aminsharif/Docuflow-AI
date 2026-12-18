# End-to-End Test Suite

- **Status:** Implemented; latest documented local run passed (see below)
- **Date:** 2026-12-18
- **Task:** Phase 5.6
- **Framework:** Playwright + Chromium
- **Location:** `e2e/` and `playwright.config.ts`

The suite exercises the running Next.js web app, FastAPI API and background worker. It uses a
test-only OpenAI/webhook stub and synthetic PDFs. No live provider or external webhook is called.

## Environment

`playwright.config.ts` starts:

| Service | Port | Purpose |
|---|---|---|
| FastAPI + worker | `8100` | Real API and durable worker in one test process |
| OpenAI/webhook stub | `9100` | Deterministic extraction and signed webhook responses |
| Next.js production build | `3100` | Browser application |

The API database comes from `E2E_DATABASE_URL`, `TEST_DATABASE_URL` or `DATABASE_URL`. The test
config applies Alembic migrations before starting the API. Use a dedicated test database: because
the fallback can select `DATABASE_URL`, do not point this suite at a database you care about.

Test-only settings:

- `APP_ENV=test`
- `RATE_LIMIT_ENABLED=false`
- `DEMO_MODE=true`
- `DEMO_SESSION_TTL_MINUTES=1`
- fixed test-only integration encryption key
- local object storage

## UI versus API setup

The suite exercises the real Next.js UI, FastAPI service, worker and PostgreSQL database. Browser
actions cover registration/login, organization creation and switching, upload, review/edit, submit,
approve/reject, processing retry, logout-all, expired-session redirect, tenant denial, demo flows
and filter/pagination resets.

Some setup and assertions deliberately use the real API through `page.request` — for example,
creating additional organizations or documents, uploading fixtures for tests focused on other
screens, and preparing approval or integration state. This keeps scenarios isolated. It also means
the automation-failure scenario's execution retry is currently API-driven, even though the
integration and execution-history screens exist; a fully browser-driven automation journey remains
future coverage.

## Covered flows

| Test file | Browser coverage | API-assisted setup |
|---|---|---|
| `auth-approval.spec.ts` | Register, logout, login, organization creation, document review, invoice edit, submit, approvals-queue approve, rejection from the detail screen, activity timeline | Upload and processing |
| `failures.spec.ts` | Processing failure notice and Retry-processing button; manual execution retry is driven through API helpers | Upload, integration, approval, execution polling/retry |
| `organization-switch.spec.ts` | Queued uploads cleared; organization settings reload/save; document filters and pagination reset; filters reset on approvals, activity and execution history | Organization and document creation |
| `security-demo.spec.ts` | Cross-tenant document denial; public demo entry/banner/fixtures; demo expiry redirect | Second tenant/document creation |
| `session-lifecycle.spec.ts` | Logout-all; expired-session global redirect and return to the original page | User/organization setup |
| `upload.spec.ts` | Invoice upload from the documents screen | None |

## Commands

Install the browser once:

```bash
npm run test:e2e:install
```

Run the suite:

```bash
npm run test:e2e
```

Run one file:

```bash
npx playwright test e2e/auth-approval.spec.ts
```

Run headed for debugging:

```bash
npx playwright test --headed
```

Playwright writes traces, screenshots and video only on failure under `test-results/`. The HTML
report is written to `playwright-report/` and is git-ignored.

## Latest documented local result

```text
15 passed (2.3m)
```

Recorded on 2026-12-18. Hosted CI runs the same suite; check the current Actions run for the
authoritative pass/fail state.

## CI

The `E2E` job:

1. starts PostgreSQL 18;
2. installs locked npm and uv dependencies;
3. installs Chromium with `--with-deps`;
4. runs `npx playwright test --reporter=list`;
5. uploads Playwright artifacts on failure.

## Limitations

- Some setup and the automation execution-retry path still use API helpers; a fully browser-driven
  automation journey is not covered yet.
- The demo expiry test waits 65 seconds for the one-minute session to expire.
- The stub provider returns fixed fictional extraction data; this is not an AI accuracy test.
- The webhook stub does not send an authenticated callback, so a successful manual retry is expected
  to remain `running` (dispatch accepted) rather than `succeeded`.
- No Firefox/WebKit projects yet.
- No accessibility or visual-regression assertions yet.
