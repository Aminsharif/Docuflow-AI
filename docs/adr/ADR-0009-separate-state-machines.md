# ADR-0009 — Separate document and workflow state machines

- **Status:** Proposed
- **Date:** 2026-12-09
- **Related:** Master plan §6.1, §6.2; product rule 5

## Context

A document's approval lifecycle and an automation's delivery lifecycle change for different
reasons. A single status column cannot express "approved but automation failed" without losing
information. Automation failure must never undo approval.

## Decision

Model two explicit state machines:

1. **Document lifecycle** (`documents.status`):
   `uploaded → queued → processing → review_required → pending_approval → approved →
   automation_pending → completed`, with `failed`, `rejected`, `automation_failed` as terminal or
   recovery states per the plan. Transitions live in a pure domain module and are validated
   server-side; the frontend cannot choose arbitrary statuses.
2. **Workflow execution lifecycle** (`workflow_executions.status`):
   `pending → dispatched → running → succeeded | failed | timed_out | retry_scheduled`, where
   `retry_scheduled → dispatched`.

Relationships:

- Approval is recorded on the document and in `approvals`; it is the authoritative business
  decision.
- Delivery state lives only on the execution.
- A delivery failure updates the execution and may move the document to `automation_failed`, but
  never changes `approved` to something else.
- Every transition writes an audit event and preserves history.

## Alternatives considered

1. **Single combined status** — cannot represent independent failure/retry states.
2. **Event-sourced document state** — more rigorous, but the plan specifies explicit tables and
   this is more machinery than the MVP needs.
3. **Status inferred from latest execution** — couples unrelated concerns and breaks when
   integrations change.

## Consequences

- UI must present both statuses clearly ("Approved — automation failed").
- Tests must cover illegal transitions and the "approval survives automation failure" rule.
- Dashboards aggregate across both state machines.

## Open questions

- Whether `completed` is required when no integration is configured (recommended: automation
  disabled means approved → completed with a recorded "no integration" outcome).
- Whether rejected documents can be reopened (recommended: no in Release 1).
