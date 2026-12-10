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

Body:

```json
{ "version": 2 }
```

`version` is the current `documents.version`; it is required for optimistic concurrency. CSRF is
required for all three endpoints. The response is the standard document object with the new
`status` and incremented `version`.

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

- Approval records, decision actors/comments and invoice version snapshots (task 3.5).
- Idempotency keys for decision retries (task 3.5).
- Audit log and atomic outbox event (task 3.6).
- Assignment of specific reviewers/approvers and an approvals queue UI (tasks 3.7–3.8).
- Blocking approval on validation errors; findings currently inform the reviewer but do not gate
  the decision.
