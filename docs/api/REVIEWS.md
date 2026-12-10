# Review Workflow API

Task 3.4 adds the review actions and backend role enforcement. Deterministic behavior only:
approving or rejecting changes document state; it does not call an external service or undo
validation findings.

## Endpoints

| Method | Path | Permission | Allowed from |
|---|---|---|---|
| POST | `/api/v1/documents/{id}/submit-for-approval` | `documents.submit` | `review_required` |
| POST | `/api/v1/documents/{id}/approve` | `documents.decide` | `pending_approval` |
| POST | `/api/v1/documents/{id}/reject` | `documents.decide` | `review_required`, `pending_approval` |

Body for submit:

```json
{ "version": 2 }
```

Body for approve/reject:

```json
{ "version": 2, "comment": "Checked against the source PDF" }
```

`version` is the current `documents.version`; it is required for optimistic concurrency. CSRF is
required for all three endpoints. The response is the standard document object with the new
`status` and incremented `version`.

## Approval records

Approve and reject store an immutable `approvals` row in the same transaction as the document
status change:

- `decision` (`approved` or `rejected`);
- `invoice_version` — the normalized invoice version seen by the approver;
- `actor_user_id` — the deciding user;
- optional `comment` (max 2000 characters);
- timestamp.

Submit does not create an approval row. A decision requires an extracted invoice; otherwise the
API returns `409 invoice_not_found`. Comments are not accepted on submit.

## Idempotency

Clients may send an `Idempotency-Key` header (max 200 characters) with submit, approve or reject.
Keys are scoped by organization and expire after 24 hours.

- Replaying the same key and operation returns the stored response without another transition or
  approval row.
- Reusing a key for a different operation returns `409 idempotency_conflict`.
- After expiry the key can be used again; the normal state/version rules then apply.
- Requests without the header are not deduplicated.

Two concurrent decisions are still guarded by the document row lock and version check; the second
request cannot apply a second decision.

## Atomic audit and outbox

The decision transaction writes:

1. the document status and version;
2. the `approvals` row;
3. an `audit_logs` entry with actor, action, resource, request id and metadata;
4. a pending `outbox_events` row (`document.approved` or `document.rejected`);
5. the idempotency record, when supplied.

Any failure rolls back all of them together. Submit writes the document status and an audit entry
only; it creates no approval or outbox row. The outbox event payload contains the document id,
document version, invoice version, decision, actor id and comment. Dispatchers and signed webhooks
arrive in Phase 4; nothing is sent yet.

## Roles

| Role | Read | Edit invoice | Submit | Approve / reject |
|---|---|---|---|---|
| Owner | Yes | Yes | Yes | Yes |
| Admin | Yes | Yes | Yes | Yes |
| Reviewer | Yes | Yes | Yes | No |
| Approver | Yes | No | No | Yes |
| Viewer | Yes | No | No | No |

Permissions are checked in both the HTTP dependency and `DocumentReviewService`; calling the
service directly cannot bypass the role check.

## State rules

```text
review_required --submit--> pending_approval --approve--> approved
       |                          |
       +----------reject----------+--> rejected
```

- Approving is only legal from `pending_approval`.
- Rejecting is legal from `review_required` or `pending_approval`.
- Submitting twice, approving an unsubmitted document or rejecting an `approved`/`rejected`
  document returns `409 invalid_transition`.
- Invoice edits remain restricted to `review_required`; once submitted the snapshot is frozen
  until a decision.
- Every successful action increments `documents.version`.

## Errors

| Code | HTTP | Cause |
|---|---|---|
| `version_conflict` | 409 | `version` does not match the current document |
| `invalid_transition` | 409 | Action is not legal from the current state |
| `invoice_not_found` | 409 | Approve/reject attempted without an extracted invoice |
| `idempotency_conflict` | 409 | Key was already used for a different action |
| `invalid_idempotency_key` | 400 | Key longer than 200 characters |
| `forbidden` | 403 | Role lacks submit/decide permission |
| `not_found` | 404 | Unknown document or no organization membership |
| `unauthenticated` | 401 | Missing or expired session |
| `csrf_failed` | 403 | Missing or mismatched CSRF token |
| `validation_error` | 422 | Missing/invalid body |

`version_conflict` and `invalid_transition` include details:

```json
{ "current_version": 3, "provided_version": 2 }
```

```json
{ "current_status": "review_required", "target_status": "approved" }
```

## Not implemented yet

- Outbox dispatch, signed webhooks and workflow execution tracking (Phase 4).
- Assignment of specific reviewers/approvers and an approvals queue UI (tasks 3.7–3.8).
- Blocking approval on validation errors; findings currently inform the reviewer but do not gate
  the decision.
- A read API for approval history (the activity UI arrives later).
