# Repository Audit — DocuFlow AI

| Field | Value |
|---|---|
| Phase | 0 — Discovery only |
| Date | 2026-12-09 |
| Repository | `D:\SaaS\Docuflow-AI` (GitHub: `Aminsharif/Docuflow-AI`) |
| Branch | `main`, tracking `origin/main` |
| HEAD | `ff92ba8 Initial commit` |
| Auditor | OpenCode (implementation agent) |
| Status | Complete — awaiting human approval before Phase 1 |

This document records only what was observed. No application code, infrastructure or production
state was modified during Phase 0. No secrets were read or printed.

---

## 1. Executive summary

The repository is effectively **empty**. It contains a single commit with a global Python
`.gitignore`, and the master plan document (currently at `docs/MASTER_PLAN.md`). There is no
application code, no frontend or backend scaffold, no database schema, no migrations, no Docker
files, no tests, no CI, no environment template and no deployment configuration.

Consequences:

- This is a **greenfield build inside an existing Git repository**, not a migration of existing code.
- There is **no existing functionality to preserve** except the Git history, the remote, the
  `.gitignore`, and the master plan content.
- The repository is **not yet a monorepo**; the target monorepo layout must be created in Phase 1.
- No secrets are present in the working tree. No `.env` file exists. None of the expected
  integration variables are set in the current shell.
- Local tooling is partially ready: Node/npm and Docker CLI are installed, a PostgreSQL 18 service
  is already running on port 5432, but the Docker daemon is not running, `pnpm`/`uv` are absent,
  and no OpenAI/R2/n8n credentials are configured.

The audit found **no blocking conflict** between the repository and the master plan. The only
structural discrepancy (plan stored under a misspelled `doces/` directory) was resolved during
the session: the folder now exists as `docs/` and the plan is at `docs/MASTER_PLAN.md`. That
rename was not performed by this audit's commands and should be reviewed/committed by the human.

---

## 2. Repository state at audit time

### 2.1 Files tracked in Git

`git ls-files` equivalent (HEAD `ff92ba8`):

| Path | Size | Purpose |
|---|---|---|
| `.gitignore` | 4,921 bytes | Global Python-oriented ignore template (from GitHub's Python.gitignore, with extras) |
| `docs/MASTER_PLAN.md` | 56,037 bytes | Master product/architecture plan, 908 lines |

No other tracked files exist.

### 2.2 Working tree

- `git status --short --branch` at the start: `## main...origin/main` plus `?? doces/`.
- During the session the untracked `doces/` directory disappeared and an untracked `docs/`
  directory appeared containing `MASTER_PLAN.md`. This was an out-of-band rename, not a Phase 0
  command. Current status: `?? docs/`.
- No modified tracked files.
- No stashes, tags, or additional local/remote branches (`git branch -a` shows only `main` and
  `origin/main`).
- Remote: `https://github.com/Aminsharif/Docuflow-AI.git` (fetch/push configured).
- `core.autocrlf = true`; Git identity configured (`Amin_sharif`).

### 2.3 Notable absence

The following do **not** exist anywhere in the repository:

- `package.json`, lockfiles, `node_modules`
- `pyproject.toml`, `requirements*.txt`, `uv.lock`, `poetry.lock`, virtualenv
- `Dockerfile`, `docker-compose.yml`, `.dockerignore`
- `alembic.ini`, `migrations/`
- `apps/`, `packages/`, `infrastructure/`, `n8n/`
- `.env`, `.env.example`, `.env.local`
- Test directories or test configuration (`pytest.ini`, `vitest.config.*`, `playwright.config.*`)
- CI/CD workflows (`.github/workflows`)
- `README.md`, `Makefile`, license
- Any application source file

### 2.4 `.gitignore` assessment

The existing file is a full Python template. Relevant points:

- `.env`, `.envrc`, `.venv`, `env/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/` are ignored.
- It contains **no Node/Next.js entries** (`.next/`, `node_modules/`, `*.tsbuildinfo`,
  `playwright-report/`, `test-results/`, `.turbo/` are not ignored).
- It contains no Docker-specific or editor-specific entries beyond a commented `.vscode/`.
- It is otherwise harmless and should be **extended, not replaced**, in Phase 1.

---

## 3. Git and change-safety assessment

| Item | Observation | Implication |
|---|---|---|
| Branches | `main` only | Implementation should use short-lived feature branches or clearly reviewable commits |
| History | Single "Initial commit" | No prior conventions or commit style to follow |
| Plan tracking | `docs/` currently untracked | The source-of-truth document should be committed before Phase 1 |
| Ignore coverage | Python only | Node build output and Playwright artifacts would currently be committed accidentally |
| Secrets in history | None found in tracked/untracked files | Clean starting point |

No destructive Git operation is proposed in Phase 0.

---

## 4. Runtime and toolchain inventory

All checks were read-only. Versions below are exactly what the local shell reported.

### 4.1 Available

| Tool | Version / status | Notes |
|---|---|---|
| Node.js | `v24.18.0` | Satisfies current Next.js requirements |
| npm | `11.16.0` | Registry `https://registry.npmjs.org/` |
| corepack | `0.35.0` | Could enable pnpm/yarn, but npm workspaces are sufficient |
| Git | `2.55.0.windows.3` | Windows host |
| Docker CLI | `29.6.2` | Client only |
| Docker Compose | `v5.3.1` | Plugin available |
| Python (PATH) | `3.13.9` (Anaconda) | `python` resolves to Anaconda installation |
| Python (py launcher) | `3.14.6` only | No 3.12/3.13 registered with `py -0p` |
| pip | `25.3` | Belongs to Anaconda Python 3.13 |
| PostgreSQL | 18 Windows service `postgresql-x64-18`, **Running** | Listening on `0.0.0.0:5432` and `[::]:5432` (PID 12408) |
| OS | Windows (win32) | Paths, line endings and Docker/WSL behavior are Windows-specific |

### 4.2 Missing or not running

| Tool | Status | Impact |
|---|---|---|
| `pnpm` | Not installed | Use npm workspaces unless pnpm is approved/installed |
| `poetry` | Not installed | Not needed if another lock strategy is chosen |
| `uv` | Not installed | Candidate Python/dependency manager; requires installation approval |
| Docker daemon | **Not reachable** (`npipe:////./pipe/dockerDesktopLinuxEngine` missing) | Docker-based local stack cannot start until Docker Desktop/WSL2 is started |
| `psql` CLI | Not on PATH | DB checks must use another client until PATH/installation is confirmed |
| n8n | No listener on 5678, not verified installed | Sandbox instance not available locally |
| Nginx | No listener on 80/443 | Not installed/running locally |
| OpenAI / R2 credentials | Not set | Live extraction/storage cannot be exercised yet |

### 4.3 Global Python packages (not a project environment)

The Anaconda base environment contains `fastapi`, `pydantic`, `sqlalchemy`, `alembic`, `pytest`,
`asyncpg`, `uvicorn` and `argon2` already installed, while `fitz` (PyMuPDF), `openai` and `psycopg`
are missing. These global, unpinned packages **must not** be used as the project environment.
They indicate a risk of accidental imports from the global interpreter; Phase 1 must create a
dedicated, locked environment.

### 4.4 Environment variables (names only — values not read or printed)

Checked in the current shell; all are **not set**:

`OPENAI_API_KEY`, `DATABASE_URL`, `POSTGRES_PASSWORD`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`,
`R2_SECRET_ACCESS_KEY`, `R2_BUCKET`, `N8N_WEBHOOK_URL`, `N8N_WEBHOOK_SECRET`, `DEMO_MODE`,
`APP_SECRET_KEY`, `SESSION_SECRET`.

This is expected for a greenfield repo. It means Phase 1 can proceed with local defaults, but
Phases 2 and 4 cannot be fully verified without provider credentials and a storage target.

---

## 5. Host and infrastructure constraints

### 5.1 Development host

| Resource | Observation |
|---|---|
| CPU | Intel Core i7-10610U (4 cores / 8 logical processors) |
| RAM | ~15.8 GB |
| Free disk (D:) | ~60.7 GB of 238.3 GB |
| Ports free at check | 3000, 8000, 5678, 80, 443, 6379 (no listeners) |
| Port in use | 5432 (local PostgreSQL 18) |

The development host is adequate for local Docker Compose or native processes. The existing
PostgreSQL service on 5432 must not be repurposed destructively; a dedicated database and role
(or a separate container on another port) is required.

### 5.2 Target deployment host (from master plan §16.2)

The known VPS is approximately **1 vCPU, 1.9 GB RAM, 30 GB disk**, already hosting Nginx, n8n,
PostgreSQL and other services. The plan explicitly states this is too constrained for a reliable
full deployment of web, API, worker and database without measurement or an upgrade.

**Phase 0 conclusion:** do not deploy. Recommend local development first, then a separate staging
host with at least 2 vCPU / 4 GB RAM. Final host sizing must be confirmed by the human.

### 5.3 Windows-specific risks

- `core.autocrlf=true`: shell scripts, Dockerfiles and generated SQL must be normalized or forced
  to LF to avoid container entrypoint failures.
- PyMuPDF, Playwright browsers and native PostgreSQL drivers require wheels/binaries for the
  chosen Python version. Python 3.14 may be too new for some pinned dependencies; Python 3.13 is
  the safer initial target.
- Docker Desktop must be running with WSL2 for Linux containers; it was not running at audit time.
- Next.js file watching and Playwright are slower on non-system drives; acceptable for this repo
  size but worth noting for dev experience.
- Long Windows paths under `node_modules` can exceed legacy limits; the project path is short
  (`D:\SaaS\Docuflow-AI`), which mitigates this.

---

## 6. Conflicts and discrepancies vs. the master plan

| # | Master plan expectation | Observed repository | Severity | Least destructive resolution |
|---|---|---|---|---|
| C1 | Plan stored at `docs/MASTER_PLAN.md` | Initially at `doces/MASTER_PLAN.md` (typo). During this session it became `docs/MASTER_PLAN.md`. | Low | No action needed now. Human should confirm the rename and commit the plan. Do **not** recreate `doces/`. |
| C2 | Structured `docs/` tree (`product/`, `architecture/`, `adr/`, `api/`, `security/`, `testing/`, `deployment/`) | Only `MASTER_PLAN.md`; `docs/adr/` created by this audit | Low | Create the remaining documentation tree incrementally in Phase 1; ADRs are delivered now. |
| C3 | Pinned/locked dependencies | Global Anaconda packages, no project manifest | Medium | Create an isolated environment with a lockfile in Phase 1; never use the global packages for the app. |
| C4 | Monorepo structure in §19 | Empty repo, single-app-shaped directory | Low | Scaffold the monorepo additively in Phase 1; no existing code to move. |
| C5 | `.env.example` with placeholders, `.env` untracked | Neither file exists; `.env` is already ignored | Low | Add `.env.example` in Phase 1 using placeholder values only. |
| C6 | Node/Next artifacts ignored | `.gitignore` is Python-only | Low | Extend (do not replace) `.gitignore` in Phase 1 before the first frontend commit. |
| C7 | Docker Compose + Nginx deployment | Docker daemon off, no compose files, no local n8n | Medium | Develop with native processes first or start Docker Desktop; compose files in Phase 1/6. No deployment in Phase 0. |
| C8 | Test strategy requires PostgreSQL integration tests | No test infrastructure or test database | Medium | Phase 1 creates a dedicated `docuflow_test` database and Pytest fixtures; never use SQLite as a substitute. |

No conflict requires changing product scope or architecture. Nothing was overwritten or deleted.

---

## 7. Existing functionality that must be preserved

Although there is no application code, the following must be preserved:

1. **Git history and remote** — keep `origin/main`; do not rewrite history or force-push.
2. **Master plan content** — `docs/MASTER_PLAN.md` is the product baseline. Future edits should be
   additive clarifications, not silent rewrites.
3. **`.gitignore` protections** — the existing `.env` and Python ignores must remain active.
4. **Human-owned local PostgreSQL 18 instance** — do not drop databases, reset roles, or change
   server configuration during development. Use a dedicated database/role only.

---

## 8. Monorepo assessment

The repository is currently a **single empty root**, not a monorepo. The plan's target layout
(`apps/web`, `apps/api`, `apps/worker`, `packages/*`, `infrastructure/*`, `n8n/*`, `docs/*`) is
appropriate for this project and is adopted without modification. Because there is no existing
code, scaffolding it is additive and low-risk.

Recommended package manager: **npm workspaces**, since npm 11 is already installed, avoiding a new
global tool. pnpm would also work but is not installed and offers no decisive benefit at this size.

---

## 9. Risk register

| ID | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R1 | Docker daemon unavailable blocks Compose-based dev | High | Medium | Start Docker Desktop + WSL2; alternatively run API/web natively against local PostgreSQL. Document both paths. |
| R2 | Existing PostgreSQL 18 instance used accidentally or destructively | Medium | High | Create dedicated `docuflow_dev` / `docuflow_test` databases and a limited role; never touch other databases. Require approval before any drop/reset. |
| R3 | Python 3.14 incompatibility with PyMuPDF/pinned deps | Medium | Medium | Target Python 3.13 (already on PATH) inside a dedicated venv; pin versions. |
| R4 | No AI/OCR/storage credentials → only mocked extraction verifiable | High initially | Medium | Build provider adapters and test with mocked responses; run live smoke test only after credentials are provided and cost caps configured. |
| R5 | Scope creep across 7 phases | High | High | Follow the phased plan; each task is small and independently reviewable; stop at phase gates. |
| R6 | Tenant-isolation bugs | Medium | Critical | Central authorization dependency, org-scoped repositories, cross-tenant test matrix, IDOR tests. |
| R7 | Webhook replay/duplicate delivery | Medium | High | HMAC + timestamp window + persisted event IDs + idempotency keys; failure-path tests. |
| R8 | Approval and outbox event not atomic | Medium | Critical | Single transaction in the approval service; test rollback behavior. |
| R9 | Windows CRLF breaks containers/scripts | Medium | Medium | `.gitattributes` with `* text=auto` and explicit LF for scripts/Dockerfiles; verify in Phase 1. |
| R10 | Underpowered production VPS | High | High | No deployment in Phase 0; require staging host sizing approval before Phase 6. |
| R11 | Unmeasured AI accuracy/cost claims | Medium | High | Build the evaluation harness; never publish accuracy or savings without measured results. |
| R12 | Public demo abuse / live side effects | Medium | High | Demo namespace isolation, quotas, prepared fixtures, sandbox-only integrations, no arbitrary upload. |
| R13 | Secret leakage into logs/repo | Medium | High | `.env` ignored, `.env.example` placeholders, structured log redaction, no secret printing. |
| R14 | Dependency drift from global Anaconda packages | High | Medium | Dedicated venv + lockfile; CI installs from the lockfile. |

---

## 10. Assumptions (need confirmation)

1. The database for local development may be a **dedicated database on the existing PostgreSQL 18
   server** rather than a new container. If Docker must be used, the daemon needs to be started.
2. **npm workspaces** are acceptable for the monorepo (pnpm not required).
3. **Python 3.13** is the target runtime, managed by a tool to be selected (`uv` recommended, but
   not installed; stdlib `venv` + `pip-tools` is the no-new-tool fallback).
4. **OpenAI** is the initial AI provider and will be supplied later; **Cloudflare R2** is the
   production storage target. Until then, adapters are tested with fakes and local filesystem.
5. **n8n** runs as an external sandbox service; local n8n is not required for Phases 1–3.
6. The product is a **self-initiated showcase** unless the human states otherwise; no customer
   claims, logos or metrics will be fabricated.
7. **Playwright** will be added in Phase 1 (setup) and exercised from Phase 3 onward.
8. The plan's **24–27 working-day** estimate is a planning range, not a delivery commitment.

---

## 11. Decisions required before Phase 1

| # | Decision | Recommended default | Why it matters |
|---|---|---|---|
| D1 | Python dependency manager | `uv` (install) with `pyproject.toml` + `uv.lock`; fallback: `venv` + `pip-tools` | Reproducible, pinned builds |
| D2 | Dev database | Dedicated `docuflow_dev` DB/role on existing PostgreSQL 18 | Avoids Docker dependency; must not disturb other DBs |
| D3 | Test database | Dedicated `docuflow_test` DB, recreated per test session | Enables SKIP LOCKED / NUMERIC / JSONB tests |
| D4 | Frontend package manager | npm workspaces | Already installed, no extra global tool |
| D5 | Auth session model | Opaque server-side session in PostgreSQL, HttpOnly cookie, CSRF double-submit | Matches plan §5.1, §14 |
| D6 | Storage for local dev | Filesystem adapter behind `ObjectStorage` interface; R2 adapter for staging/prod | No extra container, swappable |
| D7 | Demo uploads | Prepared fictional sample invoices only until Phase 5 abuse controls exist | Matches plan §13 |
| D8 | Staging host | Defer; require ≥2 vCPU / 4 GB before Phase 6 | Plan §16.2 constraint |
| D9 | Commit the plan and audit | Commit `docs/MASTER_PLAN.md`, `REPOSITORY_AUDIT.md`, `IMPLEMENTATION_PLAN.md`, ADRs | Establishes the baseline |

No decision above changes product scope. All are implementation choices consistent with the plan.

### 11.1 Approval resolution (2026-12-09)

All nine decisions were approved: npm workspaces + Python 3.13, `uv` for dependencies,
dedicated `docuflow_dev`/`docuflow_test` databases on the existing PostgreSQL 18, server-side
sessions with HttpOnly cookies and CSRF double-submit, local filesystem storage behind the
storage interface, fictional-only demo uploads, a ≥2 vCPU / 4 GB staging gate, and a baseline
commit of the Phase 0 documents. See `docs/DECISIONS.md`.

---

## 12. Phase 0 exit criteria

| Criterion | Status |
|---|---|
| Repository tree inspected | ✅ |
| Git status/history/remote inspected | ✅ |
| Existing tools and versions recorded | ✅ |
| Environment variable names checked without printing values | ✅ |
| Docker/infrastructure constraints recorded | ✅ |
| Existing functionality identified | ✅ (none beyond Git/plan/.gitignore) |
| Monorepo assessment | ✅ (currently single root; target monorepo) |
| `docs/REPOSITORY_AUDIT.md` produced | ✅ this file |
| `docs/IMPLEMENTATION_PLAN.md` produced | ✅ |
| Proposed ADRs produced | ✅ `docs/adr/` |
| No deployment or destructive action | ✅ |
| Human approval before Phase 1 | ⏳ awaiting |

**Stop point:** no Phase 1 work will begin until the human approves the plan, the ADRs and the
open decisions in §11.
