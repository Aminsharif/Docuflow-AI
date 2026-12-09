# Architecture Decision Records

Status legend: **Proposed** (awaiting human approval), **Accepted**, **Superseded**.

| ADR | Title | Status |
|---|---|---|
| [0001](ADR-0001-monorepo-and-runtime-boundaries.md) | Monorepo layout and runtime boundaries | Accepted |
| [0002](ADR-0002-authentication-sessions.md) | Authentication with server-side sessions | Accepted |
| [0003](ADR-0003-postgres-jobs-and-outbox.md) | PostgreSQL-backed durable jobs and outbox | Proposed |
| [0004](ADR-0004-object-storage.md) | Private object storage abstraction | Accepted |
| [0005](ADR-0005-extraction-pipeline.md) | Text-first extraction with provider adapters | Proposed |
| [0006](ADR-0006-money-representation.md) | Money representation and rounding | Proposed |
| [0007](ADR-0007-tenant-isolation.md) | Tenant isolation and authorization model | Proposed |
| [0008](ADR-0008-webhook-signing.md) | Webhook signing, replay protection and idempotency | Proposed |
| [0009](ADR-0009-separate-state-machines.md) | Separate document and workflow state machines | Proposed |
| [0010](ADR-0010-demo-isolation.md) | Public demo isolation and safety | Accepted |
| [0011](ADR-0011-python-runtime-and-dependencies.md) | Python runtime and dependency management | Accepted |
| [0012](ADR-0012-deployment-topology.md) | Deployment topology and infrastructure gate | Accepted |
| [0013](ADR-0013-testing-strategy.md) | Testing strategy with PostgreSQL integration tests | Proposed |

ADRs describe **proposed** decisions. A decision becomes binding only after the human approves
it and its status is changed to Accepted. Superseded ADRs are kept, not deleted.

Phase 0 approvals are recorded in [`../DECISIONS.md`](../DECISIONS.md).

ADR-0003, ADR-0006 and ADR-0009 document non-negotiable master-plan rules (transactional outbox,
Decimal money, separate state machines). They remain **Proposed** only until their remaining
implementation details (lease/retention values, rounding policy, no-integration completion) are
confirmed in their phases; the direction itself is not open.
