# State Machines

DocuFlow separates the **document lifecycle** from the **workflow execution lifecycle**. A
single column cannot represent both; automation failure must never undo approval.

## Document lifecycle

Implemented in `apps/api/app/domain/documents.py`; persisted in `documents.status`.

```text
uploaded -> queued -> processing -> review_required -> pending_approval -> approved
                         |                |                  |                 |
                         v                v                  v                 v
                       failed          rejected          rejected      automation_pending
                         |                                                   |
                         +--> queued (authorized retry)          completed <--+--> automation_failed
                                                                                   |
                                                                       automation_pending (retry)
```

| Current | Allowed next |
|---|---|
| `uploaded` | `queued` |
| `queued` | `processing`, `failed` |
| `processing` | `review_required`, `pending_approval`, `failed` |
| `review_required` | `processing`, `pending_approval`, `rejected` |
| `pending_approval` | `approved`, `rejected` |
| `approved` | `automation_pending`, `completed` |
| `automation_pending` | `completed`, `automation_failed` |
| `automation_failed` | `automation_pending` |
| `failed` | `queued` (authorized retry) |
| `rejected` | — (terminal) |
| `completed` | — (terminal) |

Rules:

- Transitions are validated in the domain layer; callers cannot set arbitrary statuses.
- Illegal transitions raise `InvalidDocumentTransition` (mapped to `409 invalid_transition` in
  services).
- Every successful status change increments `documents.version` for optimistic concurrency.
- Approval and its outbox event will be one transaction (Phase 3).
- Automation failure updates execution state and may move the document to `automation_failed`;
  it never changes `approved` back.
- Processing transitions (`uploaded`/`failed` -> `queued` -> `processing` -> `review_required` or
  `failed`) are driven by the extraction worker; API callers only enqueue work and cannot set
  `processing` or `review_required` directly.
- Review actions are explicit: `review_required -> pending_approval` (submit permission),
  `pending_approval -> approved` (decide permission) and
  `review_required`/`pending_approval -> rejected` (decide permission). Reviewers submit;
  Approvers/Owner/Admin decide. Each action checks the expected document version.
- Approve and reject write an `approvals` row with the actor, decision, comment and the
  `invoice_version` seen at decision time. Submit does not.
- Decisions also write an `audit_logs` row and a `pending` `outbox_events` row in the same
  transaction; any failure rolls back the status, approval, audit and outbox together.
- Review actions accept an organization-scoped `Idempotency-Key`; replay returns the stored
  response for 24 hours without a second transition.
- Workflow execution state is separate; approval does not create or modify
  `workflow_executions`.
- No generic status endpoint exists; every transition has a dedicated action with its own
  permission and legal source states.

`failed -> queued` is an explicit retry extension beyond the master-plan diagram; it is the only
additional edge.

## Workflow execution lifecycle

Deferred to Phase 4 (`workflow_executions` table). Planned states:

```text
pending -> dispatched -> running -> succeeded
                         |        -> failed
                         |        -> timed_out
                         -> retry_scheduled -> dispatched
```

Execution state is independent of document approval state.

## Tests

- `tests/test_document_lifecycle.py` covers the transition matrix, terminal states, unknown
  states, version increments and invalid-transition errors.
