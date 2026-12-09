# ADR-0001 — Monorepo layout and runtime boundaries

- **Status:** Accepted (2026-12-09)
- **Date:** 2026-12-09
- **Deciders:** Product owner / human reviewer
- **Related:** Master plan §7.3, §19

## Context

The repository contains no application code. The master plan targets a monorepo with a Next.js
web app, a FastAPI API, a worker process and shared packages. The worker performs extraction jobs
and outbox delivery; it shares domain code with the API but must run as an independent process.

The plan explicitly forbids premature microservices. A logical service boundary is required; a
physical one (separate deployable codebases) is not.

## Decision

Adopt the master plan's structure:

```text
apps/web          Next.js (TypeScript)
apps/api          FastAPI application + domain + workers package
apps/worker       Thin process entrypoint importing apps/api worker modules
packages/api-client, packages/shared-types
```

- One Python project (`apps/api`) owns all backend code and migrations.
- `apps/worker` is a **separate process**, not a separate codebase, so jobs and domain rules
  cannot drift.
- The web app never contains secrets or business authorization logic; it calls the API over
  `/api/v1`.
- Use **npm workspaces** for the TypeScript side (npm is installed; pnpm would add tooling
  without a demonstrated need).

## Alternatives considered

1. **Single Next.js full-stack app** — smaller footprint, but violates the Python/FastAPI target
   and weakens the separation between UI and business rules.
2. **Separate repositories per service** — rejected by the plan's anti-microservices rule and adds
   coordination cost.
3. **Monorepo with a shared Python package published internally** — unnecessary complexity for a
   single deployment unit.

## Consequences

- One `npm install` at the root; workspace scripts run per app.
- One Python lockfile and one virtual environment for API and worker.
- Docker Compose runs web, api and worker as separate containers sharing one image lineage where
  sensible.
- Import boundaries must be enforced by review (no `web` code importing Python, no worker-only
  code imported by request handlers).

## Open questions

- Confirm npm workspaces vs pnpm (recommended: npm).
- Confirm whether `apps/worker` gets its own Dockerfile or reuses the API image with a different
  command (recommended: same image, different command).
