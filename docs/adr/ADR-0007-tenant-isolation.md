# ADR-0007 — Tenant isolation and authorization model

- **Status:** Proposed
- **Date:** 2026-12-09
- **Related:** Master plan §3.2, §5.2, §8.1, §14; product rule 8

## Context

Every tenant-owned row must be protected by organization-level authorization. Roles differ per
organization. The plan mentions optional PostgreSQL row-level security (RLS) only after careful
design. The MVP needs a model that is simple to review and test for cross-tenant access.

## Decision

- Every tenant-owned table has a non-null `organization_id` (or an explicitly justified parent
  relationship that resolves to one).
- Authorization is enforced in the API layer by a central dependency:
  `require_org_role(org_id, allowed_roles)` resolving the authenticated user's membership.
- Repositories always take `organization_id` as an explicit argument; no unscoped "get by id"
  for tenant resources. Where practical, queries include both `id` and `organization_id`.
- Roles: `owner`, `admin`, `reviewer`, `approver`, `viewer`, with a single permission matrix
  module used by services and route dependencies.
- API responses never include another organization's identifiers; cross-tenant probes return
  `404` to avoid resource enumeration.
- RLS is **not** enabled initially. It is reconsidered if review shows repeated scoping mistakes
  or if a second data-access path (e.g. analytics) is added.

## Alternatives considered

1. **RLS from day one** — strong defence-in-depth, but session-variable plumbing, migration
   complexity and worker interactions add risk before the schema stabilises.
2. **Frontend filtering** — explicitly forbidden; buttons are not authorization.
3. **Per-tenant schemas/databases** — operationally heavy and unnecessary at this scale.

## Consequences

- A cross-tenant test matrix is mandatory for documents, invoices, validation, approvals,
  integrations, executions and audit logs.
- Any raw SQL must be reviewed for scoping; prefer ORM constructs with explicit filters.
- Demo and system operations must still carry a real organization scope or be clearly
  internal-only.

## Open questions

- Whether `owner` can transfer ownership in Release 1 (plan says not unless explicitly
  supported; recommended: defer).
- Whether custom roles are needed (recommended: no for Release 1).
