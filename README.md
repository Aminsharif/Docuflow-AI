# DocuFlow AI

Intelligent document processing and business automation platform.

DocuFlow AI turns supplier invoices into structured, validated data and routes approved
information into business workflows. The intended Release 1 flow is:

```text
upload -> AI extraction -> deterministic validation -> human review/edit
       -> human approval/rejection -> signed n8n automation -> execution history + audit trail
```

> **Status:** Phase 0 (discovery) is complete. Phase 1 (foundation) is in progress.
> The API skeleton (`apps/api`) runs with health/readiness/version endpoints, PostgreSQL
> models, an initial Alembic migration, cookie-session authentication with Argon2id and CSRF,
> and organizations with server-side role-based access, covered by tests.
> **There is no invoice-processing functionality yet**, the web app and worker do not exist,
> and nothing has been deployed. No accuracy, customer, savings or production claims are made.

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
| uv | latest | Python dependency manager (installed in Phase 1.2) |
| PostgreSQL | 18.x | Local dev uses `docuflow_dev` and `docuflow_test` |
| Docker + Compose | optional | Not required for the native workflow; daemon must run for Compose |
| GNU Make | optional | Not installed on the current Windows host; Linux/CI target |

## Target repository layout

```text
apps/
  web/          Next.js + TypeScript
  api/          FastAPI application, domain, services, migrations
  worker/       Background worker process
packages/
  api-client/   Typed API client
  shared-types/ Shared TypeScript types
infrastructure/ Docker, Nginx, scripts
n8n/            Workflow exports and integration documentation
docs/           Plan, audit, ADRs, architecture, security, testing, deployment
```

Only `docs/` and `apps/api/` exist today. The rest is created incrementally per the
implementation plan.

## Local development

### API (available now)

Prerequisites: PostgreSQL 18 with a dedicated role (not `postgres`) and the
`docuflow_dev` / `docuflow_test` databases. Credentials belong in the git-ignored `.env`;
use `.env.example` as the template. See [`docs/architecture/DATABASE.md`](docs/architecture/DATABASE.md).

```bash
cd apps/api
uv sync                      # creates .venv from uv.lock (Python 3.13.18)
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

```bash
cd apps/api
uv run pytest          # backend tests (uses TEST_DATABASE_URL)
uv run ruff check .
uv run ruff format --check .
uv run mypy app
```

> Commands for the web app, worker and database migrations become available as Phase 1
> tasks land. Do not assume a command works because it appears below; the README is updated
> as each target is implemented and verified.

Planned quick start (Phase 1.7):

```bash
cp .env.example .env        # fill placeholders locally; never commit .env
make install                # npm workspaces + uv sync
make migrate                # alembic upgrade head
make dev                    # docker compose up (or documented native fallback)
```

Native fallback (Windows, no Docker):

```powershell
# API
cd apps/api
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000

# Web (separate terminal)
cd apps/web
npm run dev
```

## Common commands (planned)

| Command | Purpose |
|---|---|
| `make install` | Install locked backend and frontend dependencies |
| `make dev` | Start local services |
| `make migrate` | Apply Alembic migrations |
| `make migration m="..."` | Create a new migration |
| `make test` | Backend and frontend tests |
| `make lint` | Ruff + ESLint |
| `make format` | Ruff format + Prettier |
| `make typecheck` | mypy/pyright + TypeScript |
| `make db-up` / `make db-down` | Start/stop the optional Compose database |

## Documentation

| Document | Purpose |
|---|---|
| [`docs/MASTER_PLAN.md`](docs/MASTER_PLAN.md) | Product and architecture baseline |
| [`docs/REPOSITORY_AUDIT.md`](docs/REPOSITORY_AUDIT.md) | Phase 0 findings, risks, conflicts |
| [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) | Phased tasks, dependencies, acceptance criteria |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | Approved Phase 0 decisions |
| [`docs/adr/`](docs/adr/) | Architecture decision records |
| [`docs/api/AUTH.md`](docs/api/AUTH.md) | Authentication, cookies and CSRF |
| [`docs/api/ORGANIZATIONS.md`](docs/api/ORGANIZATIONS.md) | Organizations, roles and tenant isolation |

## Security

- Never commit `.env`, credentials, API keys or document contents.
- Use `.env.example` (placeholders only) as the template.
- Report suspected vulnerabilities privately to the maintainer; do not open a public issue
  containing exploit details or secrets.
- The local development database is not production data.

## License

No license has been chosen yet. Do not assume permission to redistribute.
