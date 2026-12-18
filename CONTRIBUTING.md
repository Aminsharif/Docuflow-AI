# Contributing to DocuFlow AI

DocuFlow AI is an early-stage invoice-processing platform. Contributions are welcome while it
remains pre-1.0, but please keep changes small, tested and honest about what is verified.

Read [`SECURITY.md`](SECURITY.md) before sharing security details. Never open a public issue
containing exploit details, credentials or customer data.

## Development setup

1. Read [`docs/deployment/LOCAL_DEVELOPMENT.md`](docs/deployment/LOCAL_DEVELOPMENT.md) and choose
   the Docker Compose or native workflow.
2. Use Node.js 24, npm 11, Python 3.13, uv and PostgreSQL 18 for backend tests.
3. Install dependencies from the lockfiles:

   ```bash
   npm ci
   cd apps/api && uv sync --frozen
   ```

4. Copy `.env.example` to `.env` and fill it with local values. `.env` is git-ignored; never commit
   credentials. For integration testing, set `INTEGRATION_ENCRYPTION_KEY` as described in
   [`docs/architecture/INTEGRATIONS.md`](docs/architecture/INTEGRATIONS.md).

## Checks before opening a pull request

Run the relevant checks and include the results in the PR:

```bash
# backend
cd apps/api
uv run alembic upgrade head
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy app evaluation

# frontend and typed client (from the repository root)
npm run lint
npm run typecheck
npm run test
npm run build --workspace @docuflow/web

# browser suite and n8n workflow tests
npm run test:e2e
npm run test:n8n
```

Playwright uses a dedicated test database. Set `E2E_DATABASE_URL` or `TEST_DATABASE_URL`; the
configuration can fall back to `DATABASE_URL`, so do not point it at a database you care about.
Install Chromium once with `npm run test:e2e:install`.

## Change rules

- Add tests for behavior you change. New organization or document routes must include authorization
  and cross-tenant denial coverage.
- Do not weaken tenant isolation, CSRF protection, object authorization or the human approval rule
  ("AI extracts; deterministic code validates; a human approves").
- Keep database changes in Alembic migrations. Verify upgrade and downgrade paths and run
  `uv run alembic check`.
- When API request/response models change, regenerate the OpenAPI snapshot and typed client, then
  commit `packages/api-client/openapi.json` and `packages/api-client/src/generated/schema.d.ts`.
- Never commit secrets, `.env`, real invoice contents or personal data. Use synthetic fixtures.
- Do not add invented metrics, accuracy claims, customer references or production claims. State
  clearly what was actually tested.
- Update the README, status docs or architecture docs when behavior or known gaps change. Do not
  mark work complete while its acceptance criteria remain open.
- Match the existing style: Ruff and strict mypy for Python, ESLint/Prettier and strict TypeScript
  for web code.

## Pull requests

Use the pull-request template. Include:

- the problem and what changed;
- tests and checks run;
- screenshots for UI changes;
- migration or API-contract notes;
- security/tenant-isolation impact;
- documentation updates, including anything that remains incomplete.

Please be respectful in issues and reviews. Harassment or abusive behavior can be reported privately
to the repository owner through GitHub.

## Licensing of contributions

By contributing, you confirm that you have the right to submit the work and agree that it is
provided under the repository's [`MIT License`](LICENSE). Code copied from another project must
carry a compatible license and attribution. Note that the application depends on PyMuPDF, which is
available under AGPL/commercial terms; review dependency-license implications before distributing
the combined application.
