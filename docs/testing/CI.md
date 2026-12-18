# Continuous Integration

`.github/workflows/ci.yml` runs on pushes to `main`, pull requests and manual dispatch.

This document describes the configured checks. It is not a statement that the latest run passed:
use the CI badge or the GitHub Actions run for the current result.

## Jobs

| Job | What it verifies |
|---|---|
| `Backend` | Locked uv install, Ruff format/lint, mypy (app + evaluation), Pytest against a PostgreSQL 18 service, `pip-audit`, secret scan, mock evaluation harness, and `alembic check` (models match migrations) |
| `Frontend` | Locked npm install, ESLint, TypeScript (web + API client + E2E), Vitest (web + API client), `npm audit`, and the Next.js production build |
| `E2E` | PostgreSQL 18, locked npm/uv dependencies, Chromium, and the Playwright suite against the real API, worker and web build |
| `API contract` | Re-exports the FastAPI schema, regenerates the typed client, and fails if committed files differ |

Jobs run in parallel. The workflow uses read-only repository permissions and cancels superseded
runs on the same ref.

## Backend database

The `Backend` job starts a `postgres:18-alpine` service:

| Variable | CI value |
|---|---|
| `POSTGRES_USER` | `docuflow_app` |
| `POSTGRES_DB` | `docuflow_test` |
| `POSTGRES_PASSWORD` | Ephemeral CI-only value (not a deployable secret) |
| `TEST_DATABASE_URL` | `postgresql+asyncpg://docuflow_app:…@127.0.0.1:5432/docuflow_test` |

Tests apply Alembic migrations to the test database; no developer database is used. `alembic
check` runs afterwards against the same database to detect model/migration drift.

## Contract check

The API client is generated from OpenAPI. CI re-runs:

```bash
cd apps/api && uv run python -m scripts.export_openapi
npm run generate:api
git diff --exit-code -- packages/api-client/openapi.json \
  packages/api-client/src/generated/schema.d.ts
```

If either committed artifact changes, the job fails. Run `make openapi` locally and commit the
result after changing API schemas.

## Local equivalents

```bash
# backend
cd apps/api
uv sync --frozen
uv run ruff format --check .
uv run ruff check .
uv run mypy app evaluation
uv run pytest
uv run pip-audit
uv run python -m scripts.secret_scan
uv run python -m evaluation.run --provider mock --assert-schema-valid-rate 1.0 --assert-field-accuracy 0.95
DATABASE_URL="$TEST_DATABASE_URL" uv run alembic check

# frontend + client
npm ci
npm run lint
npm run typecheck
npm run test
npm audit --audit-level=high
npm run build --workspace @docuflow/web

# e2e (requires Chromium)
npx playwright install chromium
npx playwright test

# n8n verification scripts (currently manual; not a CI gate)
npm run test:n8n

# contract
cd apps/api && uv run python -m scripts.export_openapi && cd ../..
npm run generate:api
git diff --exit-code -- packages/api-client/openapi.json \
  packages/api-client/src/generated/schema.d.ts
```

## Known gaps

- Live AI/OCR evaluation is manual and not run in CI; CI uses the deterministic mock provider.
- No automated dependency-update bot, SBOM/container scanning or git-history secret scan.
- No Docker image build or Compose smoke test in CI.
- No deployment job; staging remains a manual, approved step (Phase 6).
- n8n workflow verification tests (`npm run test:n8n`) are not currently a CI gate.
- Web Prettier formatting is not a CI gate.
- The E2E suite is serial and includes a 65-second demo-expiry wait.
