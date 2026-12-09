# Phase 0 Approval Record

| Field | Value |
|---|---|
| Date | 2026-12-09 |
| Approver | Product owner (human) |
| Scope | Phase 0 decisions D1–D9 from `docs/REPOSITORY_AUDIT.md` §11 |
| Result | Approved; Phase 0 closed |

## Approved decisions

| # | Decision | Resolution |
|---|---|---|
| 1 | Monorepo and runtime baseline | **Approved:** npm workspaces + Python 3.13 |
| 2 | Python dependency tool | **Approved:** install and use `uv` (`pyproject.toml` + `uv.lock`) |
| 3 | Development database | **Approved:** dedicated `docuflow_dev` database on the existing PostgreSQL 18 server (plus `docuflow_test` for automated tests per ADR-0013) |
| 4 | Authentication model | **Approved:** server-side opaque sessions + HttpOnly cookie + CSRF double-submit |
| 5 | Object storage | **Approved:** local filesystem adapter now; R2 behind the same interface later |
| 6 | Demo scope | **Approved:** prepared fictional invoices only; no public arbitrary upload in Release 1 |
| 7 | Deployment gate | **Approved:** no staging deployment until a host with ≥2 vCPU / 4 GB is approved |
| 8 | Baseline commit | **Approved:** commit plan, audit, implementation plan and ADRs before Phase 1 |

## Consequences

- ADR-0001, ADR-0002, ADR-0004, ADR-0010, ADR-0011 and ADR-0012 move to **Accepted**.
- The remaining ADRs stay **Proposed** until their specific open questions are confirmed during
  the relevant phase (extraction provider details, RLS stance, callback authentication style,
  test-container choice).
- Phase 1 may begin with task **1.1** after the baseline commit. Task 1.2 requires installing
  `uv`; task 1.3 requires a PostgreSQL role/credential capable of creating `docuflow_dev` and
  `docuflow_test`.

## Outstanding prerequisites (not blockers for task 1.1)

- PostgreSQL credentials for a dedicated `docuflow_app` role (or confirmation that the human
  will create the databases).
- OpenAI API access and Cloudflare R2 bucket details (needed from Phase 2 onward, not Phase 1).
- n8n sandbox instance details (needed from Phase 4).
