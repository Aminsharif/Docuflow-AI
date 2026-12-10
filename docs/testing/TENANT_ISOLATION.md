# Cross-Tenant and IDOR Test Matrix

- **Status:** Implemented and passing
- **Date:** 2026-12-10
- **Task:** Phase 5.3
- **Test file:** `apps/api/tests/test_tenant_isolation.py`
- **Related:** `docs/security/SECURITY.md`, master plan §14

This document records the automated object-level authorization matrix. It covers every current
organization-scoped and document-scoped route, mixed paths that combine the caller's own organization
with a foreign resource id, list/filter leakage, same-organization role denials and the automation
callback boundary.

The matrix is engineering evidence, not a penetration test or a substitute for PostgreSQL
row-level security.

## Test tenants

The suite creates two independent tenants on the same API instance:

| Tenant | Owner | Resources |
|---|---|---|
| A | `tenant-a@example.com` | Organization, pending-approval PDF, invoice, extraction run, audit entry, integration, failed workflow execution |
| B | `tenant-b@example.com` | Same resource types with distinct ids and values |

Tenant B is the attacker. It is fully authenticated and owns a valid organization, so failures are
authorization decisions rather than missing authentication. Every request carries a valid session and
CSRF token.

## Cross-tenant route matrix

All cross-tenant requests return `404` so the API does not confirm that a foreign resource exists.

### Organization-scoped routes (16 cases)

| Method | Path | Case covered |
|---|---|---|
| GET | `/organizations/{org}` | Read foreign organization |
| PATCH | `/organizations/{org}` | Rename foreign organization |
| GET | `/organizations/{org}/members` | Read foreign member list |
| POST | `/organizations/{org}/switch` | Select foreign organization |
| GET | `/organizations/{org}/approvals` | Read foreign approval queue |
| GET | `/organizations/{org}/audit-logs` | Read foreign audit trail |
| GET | `/organizations/{org}/documents` | List foreign documents |
| POST | `/organizations/{org}/documents` | Upload into foreign organization |
| GET | `/organizations/{org}/integrations` | List foreign integrations |
| POST | `/organizations/{org}/integrations` | Create a foreign integration |
| GET | `/organizations/{org}/integrations/{integration}` | Read foreign integration |
| PATCH | `/organizations/{org}/integrations/{integration}` | Modify foreign integration |
| POST | `/organizations/{org}/integrations/{integration}/test` | Probe foreign integration URL |
| GET | `/organizations/{org}/automation/executions` | List foreign executions |
| GET | `/organizations/{org}/automation/executions/{execution}` | Read foreign execution |
| POST | `/organizations/{org}/automation/executions/{execution}/retry` | Retry foreign execution |

### Document-scoped routes (13 cases)

| Method | Path | Case covered |
|---|---|---|
| GET | `/documents/{document}` | Read foreign document |
| GET | `/documents/{document}/content` | Download foreign bytes |
| POST | `/documents/{document}/download-url` | Mint a foreign download URL |
| GET | `/documents/{document}/extractions` | Read foreign extraction history |
| GET | `/documents/{document}/validation` | Read foreign validation results |
| POST | `/documents/{document}/revalidate` | Run foreign validation |
| GET | `/documents/{document}/invoice` | Read foreign invoice |
| PATCH | `/documents/{document}/invoice` | Edit foreign invoice |
| POST | `/documents/{document}/process` | Queue foreign processing |
| POST | `/documents/{document}/retry` | Retry foreign processing |
| POST | `/documents/{document}/submit-for-approval` | Submit foreign document |
| POST | `/documents/{document}/approve` | Approve foreign document |
| POST | `/documents/{document}/reject` | Reject foreign document |

### Mixed-path IDOR (5 cases)

The caller uses its **own** organization id in the path but a foreign resource id:

| Method | Path | Expected |
|---|---|---|
| GET | `/organizations/{own}/integrations/{foreign}` | `404` |
| PATCH | `/organizations/{own}/integrations/{foreign}` | `404` |
| POST | `/organizations/{own}/integrations/{foreign}/test` | `404` |
| GET | `/organizations/{own}/automation/executions/{foreign}` | `404` |
| POST | `/organizations/{own}/automation/executions/{foreign}/retry` | `404` |

This proves resource lookups are scoped by organization, not only by the path organization's
membership.

## Active organization cookie

Tenant B sends a valid session cookie with `docuflow_org` pointing at tenant A's organization id.
`GET /organizations/current` returns `404 no_active_organization`; the cookie is a UI hint only and
never grants membership.

## List and filter leakage

Tenant B's own list responses must contain only tenant B records:

| Endpoint | Assertion |
|---|---|
| `GET /organizations/{own}/documents` | Only B's document id |
| `GET /organizations/{own}/approvals` | Only B's pending document |
| `GET /organizations/{own}/audit-logs` | Only B's audit resource |
| `GET /organizations/{own}/integrations` | Only B's integration |
| `GET /organizations/{own}/automation/executions` | Only B's execution |
| `GET /organizations` | Only B's organization |

Filter probes must not reveal foreign records:

| Probe | Assertion |
|---|---|
| Audit `resource_id` = A's document | Total `0` |
| Approval `q` = A's vendor name | Total `0` |
| Execution `integration_id` = A's integration | Total `0` |

## Same-organization object-level permissions

These checks use a member of tenant A with an insufficient role. Expected status is `403`, not
`404`, because the member is allowed to know the organization exists.

### Viewer

Denied for all mutating document actions, organization management, approval queue, audit,
integrations and executions. Allowed reads asserted for organization, members, document list/detail,
content, extraction history, validation and invoice.

### Reviewer

Denied for organization management, approval queue, approve/reject, integrations and executions.
Audit and document reads remain allowed.

### Approver

Denied for organization management, invoice editing, submit-for-approval, integrations and
executions. Approval queue, audit and document reads remain allowed.

## Callback boundary

A callback signed with tenant A's integration secret but carrying tenant B's execution and event ids
returns `404 execution_not_found`. The test then reads the database and confirms tenant B's execution
is still `failed`, proving the cross-tenant callback did not mutate workflow state.

## Execution

```bash
cd apps/api
uv run pytest tests/test_tenant_isolation.py -q
```

Result at time of implementation:

```text
41 passed
```

Full-suite result after adding the matrix:

```text
421 passed in 201.55s
```

Static checks also passed: `ruff format --check`, `ruff check`, `mypy app` and `alembic check`.

## Limitations

- The matrix exercises the API authorization layer; PostgreSQL row-level security is not implemented.
- Presigned object-storage URLs are trusted once minted; the current local mode returns an
  authenticated API path instead.
- The suite does not attempt to bypass the web application or browser cookie protections.
- A user who is deliberately a member of both organizations can access both; that is intended.
- Import/export, invitation-acceptance and future demo-session routes are not covered because they do
  not exist yet.
- Rate-limit counters are excluded from assertions; task 5.2 covers abuse limits separately.
