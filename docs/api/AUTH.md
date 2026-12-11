# Authentication API

Phase 1.4 implements browser authentication with **server-side sessions**, **Argon2id**
passwords, **HttpOnly cookies** and **CSRF double-submit**. There is no bearer-token API yet.

Base path: `/api/v1`.

## Endpoints

| Method | Path | Purpose | Auth | Status codes |
|---|---|---|---|---|
| GET | `/auth/csrf` | Issue or reuse a CSRF token | None | 200 |
| POST | `/auth/register` | Create account and start a session | CSRF | 201, 409, 422 |
| POST | `/auth/login` | Authenticate and start a session | CSRF | 200, 401, 429, 422 |
| POST | `/auth/logout` | Revoke the current session | Session + CSRF | 204, 401 |
| POST | `/auth/logout-all` | Revoke every session for the user | Session + CSRF | 204, 401 |
| POST | `/auth/verify-email` | Consume a verification token | CSRF | 200, 400, 429 |
| POST | `/auth/verify-email/resend` | Resend verification to the current user | Session + CSRF | 202, 401, 429 |
| POST | `/auth/forgot-password` | Request a reset link (generic response) | CSRF | 202, 429 |
| POST | `/auth/reset-password` | Set a new password and revoke sessions | CSRF | 204, 400, 429 |
| GET | `/users/me` | Current user | Session | 200, 401 |
| PATCH | `/users/me` | Update display name | Session + CSRF | 200, 401, 422 |

`POST /auth/register` accepts `email`, `password` (12–128 characters) and `display_name`.
It returns the user and sets both cookies, then sends a verification email if the provider is
configured. Login is not blocked while the address is unverified; the UI shows a resend banner.

## Cookies

| Cookie | HttpOnly | SameSite | Secure | Purpose |
|---|---|---|---|---|
| `docuflow_session` | Yes | `Lax` | Configurable (required in production) | Opaque session token |
| `docuflow_csrf` | No (readable by the app) | `Lax` | Configurable | CSRF double-submit value |

`SESSION_COOKIE_NAME`, `CSRF_COOKIE_NAME`, `SESSION_TTL_MINUTES` and `COOKIE_SECURE` configure
these. Only a SHA-256 hash of the session token is stored in `sessions`; the raw token exists
only in the cookie.

## CSRF flow (required for POST/PUT/PATCH/DELETE)

1. `GET /api/v1/auth/csrf` — sets the CSRF cookie and returns `{"csrf_token": "..."}`.
2. Read the token from the cookie **or** the response body.
3. Send it in the `X-CSRF-Token` header on every unsafe request.

```javascript
// Same-origin fetch example
await fetch("/api/v1/auth/csrf", { credentials: "same-origin" });
const csrf = document.cookie
  .split("; ")
  .find((row) => row.startsWith("docuflow_csrf="))
  ?.split("=")[1];

await fetch("/api/v1/auth/login", {
  method: "POST",
  credentials: "same-origin",
  headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
  body: JSON.stringify({ email, password }),
});
```

Login and registration **rotate** the CSRF token; the cookie jar picks up the new value.
Logout clears both cookies. The comparison uses constant-time equality.

## Email delivery

`EMAIL_PROVIDER=console` logs verification/reset/invitation events without message bodies.
`EMAIL_PROVIDER=smtp` sends through `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURE`, `SMTP_USER`,
`SMTP_PASSWORD`, `SMTP_FROM` (or `EMAIL_FROM`) and optional `EMAIL_REPLY_TO`. Verification and
reset tokens are 256-bit random values stored only as SHA-256 hashes, expire on a configurable
TTL and are single-use. Invitation tokens follow the same pattern.

## Error codes

All errors use the standard envelope:

```json
{ "error": { "code": "...", "message": "...", "details": null, "request_id": "..." } }
```

| Code | HTTP | Meaning |
|---|---|---|
| `validation_error` | 422 | Schema validation failed (input values are never echoed) |
| `csrf_failed` | 403 | Missing or mismatched CSRF header |
| `invalid_credentials` | 401 | Wrong email/password or suspended account (generic message) |
| `unauthenticated` | 401 | Missing, expired or revoked session |
| `email_taken` | 409 | Registration email already exists |
| `rate_limited` | 429 | Too many attempts; `details.retry_after_seconds` provided |

## Security behaviour

- Argon2id via `pwdlib`; hashes are never returned or logged.
- Unknown-email logins still perform a password verification to reduce timing differences.
- Emails are trimmed and lowercased before lookup and storage.
- Session tokens are 256-bit random values; expiry and revocation are checked on every request.
- `last_used_at` is updated at most once per minute to avoid a write per request.
- Password and session data are excluded from logs; request logs contain method, path, status,
  duration and request ID only.
- Login is rate-limited by client IP + email; registration by client IP. **The limiter is
  in-process**, so with multiple workers the effective limit multiplies. Phase 5 replaces it
  with a shared mechanism.
- In production, startup fails if `APP_SECRET_KEY` is left at its development default or if
  `COOKIE_SECURE` is false.

## Not implemented yet

- MFA, device/session management UI, suspicious-login detection.
- Account lockout and user-visible session lists.
- Audit logging of authentication events (Phase 3 follow-up).
