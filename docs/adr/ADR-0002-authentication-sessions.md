# ADR-0002 — Authentication with server-side sessions

- **Status:** Accepted (2026-12-09)
- **Date:** 2026-12-09
- **Related:** Master plan §5.1, §14

## Context

The product needs browser authentication for a multi-tenant SaaS. Requirements: Argon2id
hashing, secure HttpOnly SameSite cookies, CSRF protection, session expiry/revocation,
logout-all-sessions, no tokens or hashes in API responses or logs.

The frontend and API are separate services. If the browser calls the API cross-origin, cookies
and CSRF become harder to secure and reason about.

## Decision

- Passwords hashed with **Argon2id** using a maintained library (e.g. `argon2-cffi` or
  `pwdlib[argon2]`).
- Authentication uses **opaque session tokens**, not JWTs:
  - 256-bit random token in an `HttpOnly`, `SameSite=Lax`, `Secure` (production) cookie.
  - Only a SHA-256 hash of the token is stored in `sessions`.
  - Sessions have `created_at`, `last_used_at`, `expires_at`, `revoked_at`, user agent/IP hash.
- **CSRF double-submit**: a non-HttpOnly CSRF cookie plus an `X-CSRF-Token` header, compared
  server-side, required for state-changing requests.
- The web app proxies `/api/*` to FastAPI (same origin in the browser) to avoid third-party
  cookie behaviour and simplify CORS.
- Logout revokes the current session; "logout all" revokes all sessions for the user.

## Alternatives considered

1. **JWT access tokens** — stateless but revocation is hard, and refresh-token storage adds
   complexity; the plan requires revocation.
2. **Third-party auth provider** — faster, but adds vendor dependency and cost, and complicates
   the self-hosted showcase.
3. **Cookie sessions without CSRF tokens** — relies solely on SameSite, which is insufficient
   defence-in-depth.

## Consequences

- Every authenticated request performs one indexed session lookup; acceptable at MVP scale.
- Session table grows; a cleanup job removes expired rows.
- Same-origin proxying is required in dev (Next rewrites) and production (Nginx / Next).
- Rate limiting on login and password reset is mandatory.

## Open questions

- Cookie domain and exact SameSite value in staging/production (depends on final hostnames).
- Whether device/session management UI is included in Release 1 (recommended: logout-all only).
