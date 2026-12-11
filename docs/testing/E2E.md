# End-to-End Test Suite

- **Status:** Implemented and passing
- **Date:** 2026-12-11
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
config applies Alembic migrations before starting the API.

Test-only settings:

- `APP_ENV=test`
- `RATE_LIMIT_ENABLED=false`
- `DEMO_MODE=true`
- `DEMO_SESSION_TTL_MINUTES=1`
- fixed test-only integration encryption key
- local object storage

## UI versus API setup

The current UI does not yet contain:

- an upload screen;
- an automation or execution-history screen;
- an integration configuration screen.

Therefore the E2E suite uses real browser actions for screens that exist, and API setup for upload,
processing and automation. This boundary is deliberate and must be removed as those screens are
implemented.

## Covered flows

| Test file | Browser coverage | API-assisted setup |
|---|---|---|
| `auth-approval.spec.ts` | Register, logout, login, organization creation, document review, invoice edit, submit, approvals queue approve, activity timeline | Upload |
| `auth-approval.spec.ts` | Document detail reject | Upload/processing |
| `failures.spec.ts` | Processing failure and retry button | Upload |
| `failures.spec.ts` | Automation failure and manual execution retry | Upload, integration, approval |
| `security-demo.spec.ts` | Cross-tenant document denial | Second tenant and document |
| `security-demo.spec.ts` | Public demo entry, banner and three fixtures | None |
| `security-demo.spec.ts` | Demo expiry redirects to login | None |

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

## Result at implementation time

```text
7 passed (2.6m)
```

Including:

- approval browser flow;
- reject browser flow;
- processing failure + retry;
- automation failure + manual retry;
- cross-tenant denial;
- demo fixtures/banner;
- demo expiry.

## CI

The `E2E` job:

1. starts PostgreSQL 18;
2. installs locked npm and uv dependencies;
3. installs Chromium with `--with-deps`;
4. runs `npx playwright test --reporter=list`;
5. uploads Playwright artifacts on failure.

## Limitations

- Upload/processing/automation setup uses the API because those screens do not exist yet.
- The demo expiry test waits 65 seconds for the one-minute session to expire.
- The stub provider returns fixed fictional extraction data; this is not an AI accuracy test.
- The webhook stub does not send an authenticated callback, so a successful manual retry is expected
  to remain `running` (dispatch accepted) rather than `succeeded`.
- No Firefox/WebKit projects yet.
- No accessibility or visual-regression assertions yet.
