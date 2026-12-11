# Organizations and authorization

Phase 1.5 adds organizations, memberships and centralized role checks. Every organization-owned
operation resolves the caller's **active membership** server-side; the browser never supplies an
organization ID that is trusted without a membership check.

## Endpoints

All paths are under `/api/v1`. Unsafe methods require the CSRF header described in
[`AUTH.md`](AUTH.md).

| Method | Path | Permission | Purpose |
|---|---|---|---|
| POST | `/organizations` | Authenticated | Create organization; creator becomes Owner |
| GET | `/organizations` | Authenticated | List the caller's active memberships |
| GET | `/organizations/current` | Authenticated | Active organization from the cookie |
| GET | `/organizations/{id}` | `organization.read` | Organization detail |
| PATCH | `/organizations/{id}` | `organization.manage` | Update name / default currency |
| GET | `/organizations/{id}/members` | `members.read` | Member list |
| PATCH | `/organizations/{id}/members/{user_id}` | `members.manage` | Change a non-owner role |
| DELETE | `/organizations/{id}/members/{user_id}` | `members.manage` | Remove a member |
| GET | `/organizations/{id}/invitations` | `members.manage` | Pending invitations |
| POST | `/organizations/{id}/invitations` | `members.manage` | Email a single-use invitation |
| DELETE | `/organizations/{id}/invitations/{invitation_id}` | `members.manage` | Revoke a pending invitation |
| POST | `/invitations/accept` | Authenticated + CSRF | Accept an invitation for the signed-in email |
| POST | `/organizations/{id}/switch` | `organization.read` | Set the active-organization cookie |

Pagination: `limit` (1–100, default 20) and `offset` (≥ 0). Responses include `items`,
`total`, `limit`, `offset`.

## Roles and permissions

Defined once in `app/domain/roles.py` and enforced by FastAPI dependencies, not the frontend.

| Permission | Owner | Admin | Reviewer | Approver | Viewer |
|---|---|---|---|---|---|
| `organization.read` | Yes | Yes | Yes | Yes | Yes |
| `members.read` | Yes | Yes | Yes | Yes | Yes |
| `organization.manage` | Yes | Yes | No | No | No |
| `members.manage` | Yes | Yes | No | No | No |
| `documents.upload` | Yes | Yes | Yes | Yes | No |
| `documents.read` | Yes | Yes | Yes | Yes | Yes |
| `documents.edit` | Yes | Yes | Yes | No | No |
| `documents.submit` | Yes | Yes | Yes | No | No |
| `documents.decide` | Yes | Yes | No | Yes | No |
| `documents.process` | Yes | Yes | Yes | Yes | No |
| `audit.read` | Yes | Yes | Yes | Yes | No |
| `integrations.read` | Yes | Yes | No | No | No |
| `integrations.manage` | Yes | Yes | No | No | No |

Document-specific permissions (edit, approve, automation, audit) are added with those features.
An unknown or missing role grants nothing.

## Tenant isolation behaviour

- A non-member requesting an organization gets **404** — the service does not confirm that the
  organization exists.
- A member without the required permission gets **403** with code `forbidden`.
- A suspended membership is treated as absent (**404**).
- `GET /organizations` returns only the caller's memberships; there is no admin-wide listing.
- The `docuflow_org` cookie is a **UI hint only**. Every request re-validates membership through
  the path organization ID; tampering with the cookie cannot grant access.

Cross-tenant tests cover read, member list, update and switch attempts from a second account.

## Creating an organization

`POST /organizations` accepts:

```json
{ "name": "Acme Inc", "slug": "acme-inc", "default_currency": "USD" }
```

- `slug` is optional; when omitted it is derived from the name (lowercase, hyphenated).
- Generated slugs that collide receive a random suffix (for example `acme-1a2b3c`).
- An explicitly requested slug that is already in use returns **409** `slug_taken`.
- Slugs are globally unique (they are intended for URLs), even across organizations.
- Creation inserts the organization and the Owner membership in one transaction. A failure
  leaves neither row behind.

## Active organization

Creating an organization and `POST /organizations/{id}/switch` set the
`ACTIVE_ORG_COOKIE_NAME` cookie (default `docuflow_org`, HttpOnly, SameSite=Lax). Logout does not
clear it, but `GET /organizations/current` returns `404 no_active_organization` if the cookie is
missing, malformed or points to an organization the user cannot access.

## Error codes

| Code | HTTP | Meaning |
|---|---|---|
| `not_found` | 404 | Organization inaccessible or nonexistent |
| `forbidden` | 403 | Member lacks the required permission |
| `slug_taken` | 409 | Requested slug already exists |
| `no_active_organization` | 404 | Active-org cookie is missing or invalid |
| `validation_error` | 422 | Invalid name, slug, currency or pagination |

## Not implemented yet

- Ownership transfer, organization deletion, custom roles.
- Audit-log entries for membership changes (Phase 3 follow-up).
- Member invitations are limited to existing-account acceptance; invitees create or sign in
  with the invited email before accepting.
