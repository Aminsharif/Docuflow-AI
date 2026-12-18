# DocuFlow AI

[![CI](https://github.com/Aminsharif/Docuflow-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/Aminsharif/Docuflow-AI/actions/workflows/ci.yml)

Intelligent document processing and business automation platform.

DocuFlow AI turns supplier invoices into structured, validated data and routes approved
information into business workflows. The Release 1 workflow is:

```text
upload -> AI extraction -> deterministic validation -> human review/edit
       -> human approval/rejection -> signed n8n automation -> execution history + audit trail
```

> **Status:** The local Release 1 workflow is implemented through extraction, validation, human
> review, approval/rejection, signed n8n callbacks, execution history and audit. Phase 5 hardening
> and QA are **partial**; Phase 6 (staging/operations) has not started and requires explicit
> approval for host, DNS, TLS, object storage and provider credentials. Open work is tracked in
> [`docs/RECOVERY_PLAN.md`](docs/RECOVERY_PLAN.md) and includes approval assignment/history, usage
> metering, accessibility/responsive coverage, live AI verification, the soft-delete decision, and
> the PRD, architecture, API-guide and test-plan deliverables.
>
> The API (`apps/api`) provides health/readiness/version endpoints, PostgreSQL models, Alembic
> migrations, cookie-session authentication with Argon2id and CSRF, organizations with server-side
> role-based access, uploads, extraction jobs, validation, review, approvals and n8n
> integration/execution APIs. The web app (`apps/web`) provides login/registration, email
> verification and password recovery, an organization switcher, dashboard, document
> upload/list/review, approvals, audit timeline, n8n integration/execution screens, member
> invitations and settings pages, using the generated `packages/api-client`.
> A Docker Compose local stack runs PostgreSQL, API, worker and web. GitHub Actions covers
> backend, frontend, E2E and API-contract drift; see the badge above for current status.
> Uploads are queued, processed by the worker, persisted as normalized invoices and validated by
> deterministic rules; findings are stored and exposed through read/revalidate endpoints.
> Reviewers can read and edit invoices with optimistic concurrency, line-item replacement and
> field-change history. Approved review actions are role-gated: reviewers submit, approvers decide,
> viewers are read-only; decisions store an actor/comment/invoice-version snapshot and support
> idempotent retries. Approval decisions also write an audit entry and an outbox event in the same
> transaction.
> Authenticated callbacks, execution history and manual retry are implemented, and the web app
> includes n8n integration configuration and execution history screens. Workflow activation and
> customer workflows do not exist yet.
>
> **Live OpenAI calls have not been made; tests use mocked providers.** Nothing has been deployed.
> Known deployment blockers are listed in [`docs/security/SECURITY.md`](docs/security/SECURITY.md).
> No accuracy, customer, savings or production claims are made.

The product and architecture baseline is [`docs/MASTER_PLAN.md`](docs/MASTER_PLAN.md). Discovery
findings and the phased build plan are in [`docs/REPOSITORY_AUDIT.md`](docs/REPOSITORY_AUDIT.md)
and [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md).

## Principles

- AI extracts; deterministic application code validates; an authorized human approves.
- AI never approves an invoice or initiates an external business action.
- PostgreSQL is the source of truth; n8n orchestrates external integrations only.
- Document approval status and workflow execution status are separate state machines.
- Every tenant-owned record is protected by organization-level authorization.
- The public demo is isolated, fictional and sandbox-only.

## Prerequisites

| Tool | Version used | Notes |
|---|---|---|
| Node.js | 24.x | npm 11.x; npm workspaces |
| Python | 3.13 | Isolated environment; never the Anaconda base |
| uv | 0.13.13 | Python dependency manager (pinned in CI) |
| PostgreSQL | 18.x | Local dev uses `docuflow_dev` and `docuflow_test` |
| Docker + Compose | optional | Not required for the native workflow; daemon must run for Compose |
| GNU Make | optional | Not installed on the current Windows host; Linux/CI target |

## Repository layout

```text
apps/
  web/          Next.js + TypeScript
  api/          FastAPI application, worker, models, migrations and tests
packages/
  api-client/   Typed API client
e2e/            Playwright browser tests
infrastructure/ Docker initialization and supporting infrastructure
n8n/            Importable sandbox workflows, tests and runbooks
docs/           Plan, audit, ADRs, architecture, security, testing, deployment
```

The worker runs from `apps/api/app/workers/`; there is no separate worker package.

## Local development

### Docker Compose (all services)

Requires Docker Desktop/Engine with Compose v2. Compose uses its own PostgreSQL volume on host
port `5433` and does not touch the host database.

```bash
cp .env.compose.example .env.compose   # fill POSTGRES_PASSWORD and APP_SECRET_KEY
docker compose --env-file .env.compose up --build
# or: make dev
```

Set `INTEGRATION_ENCRYPTION_KEY` in that file as well before configuring automation integrations;
without it, integration endpoints return `encryption_not_configured`.

| URL | Service |
|---|---|
| `http://localhost:3000` | Web app |
| `http://localhost:8000/api/v1/health` | API liveness |
| `http://localhost:8000/api/v1/ready` | API readiness |
| `http://localhost:8000/api/docs` | OpenAPI UI |

The API container applies migrations on start. See
[`docs/deployment/LOCAL_DEVELOPMENT.md`](docs/deployment/LOCAL_DEVELOPMENT.md) for services,
reset warnings and troubleshooting.

### API (native)

Prerequisites: PostgreSQL 18 with a dedicated role (not `postgres`) and the
`docuflow_dev` / `docuflow_test` databases. Credentials belong in the git-ignored `.env`;
use `.env.example` as the template. See [`docs/architecture/DATABASE.md`](docs/architecture/DATABASE.md).

```bash
cd apps/api
uv sync --frozen             # creates .venv from uv.lock (Python 3.13.18)
uv run alembic upgrade head  # apply migrations (uses DATABASE_URL)
uv run uvicorn app.main:app --reload --port 8000 --no-access-log
```

Then:

| URL | Purpose |
|---|---|
| `http://localhost:8000/api/v1/health` | Liveness (no dependencies) |
| `http://localhost:8000/api/v1/ready` | Readiness (requires `DATABASE_URL`) |
| `http://localhost:8000/api/v1/version` | Application metadata |
| `http://localhost:8000/api/docs` | OpenAPI UI (disabled in production) |

`/ready` returns `503` until `DATABASE_URL` is configured and reachable.

Authentication uses HttpOnly session cookies plus CSRF double-submit. Before any
state-changing request, call `GET /api/v1/auth/csrf` and send the returned token in
`X-CSRF-Token`. See [`docs/api/AUTH.md`](docs/api/AUTH.md) for the full flow.

Email verification, password reset and invitations use the configured sender. Set
`EMAIL_PROVIDER=console` for development (events are logged without message bodies) or
`EMAIL_PROVIDER=smtp` with `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURE`, `SMTP_USER`,
`SMTP_PASSWORD` and `SMTP_FROM`/`EMAIL_FROM`. SMTP credentials belong only in the git-ignored
`.env`.

```bash
cd apps/api
uv run pytest          # backend tests (uses TEST_DATABASE_URL)
uv run ruff check .
uv run ruff format --check .
uv run mypy app
```

### Web app (native)

```bash
# from the repository root
npm ci
npm run dev:web        # Next.js on http://localhost:3000
```

The web app proxies `/api/*` to `API_ORIGIN` (default `http://127.0.0.1:8000`), so cookies and
CSRF are same-origin in the browser. See
[`docs/architecture/FRONTEND.md`](docs/architecture/FRONTEND.md) and
[`apps/web/.env.example`](apps/web/.env.example).

```bash
npm run test --workspace @docuflow/web
npm run lint --workspace @docuflow/web
npm run typecheck --workspace @docuflow/web
npm run build --workspace @docuflow/web
```

Start the API first, then open `http://localhost:3000`, register, and create an organization.
The app shell, organization switcher, auth pages, upload/document review flow, approvals, activity,
automation and settings screens are implemented. See `docs/RECOVERY_PLAN.md` for remaining gaps.

Worker (native):

```bash
cd apps/api
uv run python -m app.workers.runner
```

> The worker polls the durable job queue, runs the `extract_invoice` handler and dispatches the
> outbox. If no provider credentials are configured, documents queued for extraction fail with
> `provider_not_configured` and can be retried after configuration.

## Common commands

| Command | Purpose |
|---|---|
| `make install` | Install locked backend and frontend dependencies |
| `make dev` | Start the full local stack (Phase 1.7) |
| `make dev-api` / `make dev-web` | Run one service natively |
| `make migrate` | Apply Alembic migrations |
| `make migration m="..."` | Create a new migration |
| `make openapi` | Export the API schema and regenerate the typed client |
| `make eval` | Run the deterministic mock extraction evaluation |
| `make test` | Backend and frontend tests |
| `npm run test:e2e` | Run the Playwright E2E suite |
| `make e2e` / `make e2e-install` | Run E2E / install Chromium |
| `make audit` | Run pip-audit, npm audit and secret scan |
| `make lint` | Ruff + ESLint |
| `make format` | Ruff format + Prettier |
| `make typecheck` | mypy + TypeScript |
| `make db-up` / `make db-down` | Start/stop the optional Compose database |

`make` is optional on Windows; run the underlying `uv` and `npm` commands directly if it is
not installed.

## Documentation

| Document | Purpose |
|---|---|
| [`SECURITY.md`](SECURITY.md) | Vulnerability reporting and security policy |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Development setup, quality gates and contribution process |
| [`docs/MASTER_PLAN.md`](docs/MASTER_PLAN.md) | Product and architecture baseline |
| [`docs/REPOSITORY_AUDIT.md`](docs/REPOSITORY_AUDIT.md) | Phase 0 findings, risks, conflicts |
| [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) | Phased tasks, dependencies, acceptance criteria |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | Approved Phase 0 decisions |
| [`docs/adr/`](docs/adr/) | Architecture decision records |
| [`docs/api/AUTH.md`](docs/api/AUTH.md) | Authentication, cookies and CSRF |
| [`docs/api/ORGANIZATIONS.md`](docs/api/ORGANIZATIONS.md) | Organizations, roles and tenant isolation |
| [`docs/api/CLIENT.md`](docs/api/CLIENT.md) | Generated typed client, CSRF and regeneration |
| [`docs/api/DOCUMENTS.md`](docs/api/DOCUMENTS.md) | Secure invoice upload and file validation |
| [`docs/api/INVOICES.md`](docs/api/INVOICES.md) | Invoice read/edit, concurrency and field history |
| [`docs/api/APPROVALS.md`](docs/api/APPROVALS.md) | Approvals queue filters and pagination |
| [`docs/api/ACTIVITY.md`](docs/api/ACTIVITY.md) | Audit timeline API and roles |
| [`docs/api/INTEGRATIONS.md`](docs/api/INTEGRATIONS.md) | Encrypted integration configuration and tests |
| [`docs/api/CALLBACKS.md`](docs/api/CALLBACKS.md) | Authenticated n8n callbacks and execution states |
| [`docs/api/EXECUTIONS.md`](docs/api/EXECUTIONS.md) | Workflow execution history, filters and manual retry |
| [`docs/api/REVIEWS.md`](docs/api/REVIEWS.md) | Submit, approve/reject and review role matrix |
| [`docs/api/VALIDATION.md`](docs/api/VALIDATION.md) | Stored validation findings and revalidation |
| [`docs/architecture/FRONTEND.md`](docs/architecture/FRONTEND.md) | Next.js structure, auth flow and testing |
| [`docs/architecture/STORAGE.md`](docs/architecture/STORAGE.md) | Object storage adapters, keys and configuration |
| [`docs/architecture/STATE_MACHINES.md`](docs/architecture/STATE_MACHINES.md) | Document and workflow lifecycle rules |
| [`docs/architecture/JOBS.md`](docs/architecture/JOBS.md) | Durable queue, claiming, leases and retries |
| [`docs/architecture/EXTRACTION.md`](docs/architecture/EXTRACTION.md) | PDF text extraction, limits and scanned detection |
| [`docs/architecture/AI_EXTRACTION.md`](docs/architecture/AI_EXTRACTION.md) | Invoice schema, OCR/LLM adapters and provider safety |
| [`docs/architecture/VALIDATION.md`](docs/architecture/VALIDATION.md) | Deterministic validation rules, severity and finding contract |
| [`docs/architecture/OUTBOX.md`](docs/architecture/OUTBOX.md) | Atomic decision, audit log and outbox events |
| [`docs/architecture/INTEGRATIONS.md`](docs/architecture/INTEGRATIONS.md) | Integration secrets, encryption, masking and test connections |
| [`docs/architecture/WORKFLOWS.md`](docs/architecture/WORKFLOWS.md) | Workflow execution lifecycle and isolation |
| [`docs/architecture/RATE_LIMITING.md`](docs/architecture/RATE_LIMITING.md) | Shared rate limits, quotas and 429 behaviour |
| [`docs/architecture/DEMO_MODE.md`](docs/architecture/DEMO_MODE.md) | Isolated public demo sessions, fixtures, quotas and cleanup |
| [`docs/n8n/WF-01-INVOICE-APPROVED.md`](docs/n8n/WF-01-INVOICE-APPROVED.md) | Sandbox workflow signature verification and deduplication |
| [`docs/testing/FAILURE_SCENARIOS.md`](docs/testing/FAILURE_SCENARIOS.md) | Duplicate, replay, retry and dead-letter scenario coverage |
| [`docs/testing/TENANT_ISOLATION.md`](docs/testing/TENANT_ISOLATION.md) | Cross-tenant and object-level authorization matrix |
| [`docs/testing/AI_EVALUATION.md`](docs/testing/AI_EVALUATION.md) | Extraction fixture set, metrics, mock/live runs and cost caveats |
| [`docs/testing/E2E.md`](docs/testing/E2E.md) | Playwright setup, covered flows, CI job and limitations |
| [`docs/security/SECURITY.md`](docs/security/SECURITY.md) | Threat model, controls and route authorization checklist |
| [`docs/security/DEPENDENCY_SECURITY.md`](docs/security/DEPENDENCY_SECURITY.md) | Dependency audit and secret-scan results, triage and limitations |
| [`docs/security/RETENTION.md`](docs/security/RETENTION.md) | Retention by data type and deletion behaviour |
| [`docs/security/PRIVACY_NOTICE.md`](docs/security/PRIVACY_NOTICE.md) | Data categories, processors, retention and contact placeholders |
| [`docs/deployment/LOCAL_DEVELOPMENT.md`](docs/deployment/LOCAL_DEVELOPMENT.md) | Compose and native local workflows |
| [`docs/testing/CI.md`](docs/testing/CI.md) | GitHub Actions jobs, contract drift and gaps |

## Security

- See [`SECURITY.md`](SECURITY.md) for how to report vulnerabilities privately and for the
  supported-version policy. The implementation threat model and residual risks are in
  [`docs/security/SECURITY.md`](docs/security/SECURITY.md).
- Never commit `.env`, credentials, API keys or document contents.
- Use `.env.example` (placeholders only) as the template.
- The local development database is not production data.

## Contributing

Read [`CONTRIBUTING.md`](CONTRIBUTING.md) before opening a pull request. Contributions are accepted
under the repository's MIT License. Do not include secrets or real invoice data in issues, tests,
logs or fixtures.

## License

DocuFlow AI's original source code is available under the [MIT License](LICENSE). Third-party
dependencies retain their own licenses. In particular, PyMuPDF is offered under AGPL/commercial
terms; review those terms before redistributing the combined application or operating it
commercially.
