# Shared Rate Limiting

Task 5.2 replaces the per-process limiter with a PostgreSQL-backed fixed-window limiter shared by
all API workers. No Redis is required.

## Storage and algorithm

Table `rate_limit_counters`:

| Column | Purpose |
|---|---|
| `scope` | Action family, e.g. `upload.organization` |
| `key_hash` | SHA-256 of the caller/tenant key; raw emails/IPs are not stored |
| `window_start` | Fixed window boundary |
| `count` | Attempts in the window |
| `expires_at` | Window end for cleanup |
| `updated_at` | Last increment |

Each check performs one atomic `INSERT … ON CONFLICT DO UPDATE … RETURNING count`. Every process
sees the same counter. Over-limit requests return:

```json
{
  "error": {
    "code": "rate_limited",
    "message": "Too many attempts. Try again later.",
    "details": {
      "retry_after_seconds": 30,
      "scope": "review.action",
      "limit": 60,
      "window_seconds": 60
    }
  }
}
```

plus `Retry-After: <seconds>`.

## Limits

| Scope | Key | Default limit / window | Setting |
|---|---|---|---|
| `auth.login` | client IP + normalized email | 10 / 300 s | `LOGIN_RATE_LIMIT_*` |
| `auth.register` | client IP | 5 / 3600 s | `REGISTRATION_RATE_LIMIT_*` |
| `upload.user` | org + user | 30 / 300 s | `UPLOAD_RATE_LIMIT_*` |
| `upload.organization` | org | 100 / 3600 s | `UPLOAD_ORG_QUOTA_PER_HOUR` |
| `document.process` | org + acting user | 60 / 60 s | `PROCESS_RATE_LIMIT_*` |
| `document.revalidate` | org + acting user | 60 / 60 s | `VALIDATION_RATE_LIMIT_*` |
| `review.action` | org + acting user | 60 / 60 s | `REVIEW_RATE_LIMIT_*` |
| `integrations.manage` | org + acting user | 30 / 60 s | `INTEGRATION_RATE_LIMIT_*` |
| `execution.retry` | org + acting user | 20 / 60 s | `EXECUTION_RETRY_RATE_LIMIT_*` |
| `callback.n8n` | client IP | 120 / 60 s | `CALLBACK_RATE_LIMIT_*` |

`RATE_LIMIT_ENABLED=false` disables checks (used by unrelated test fixtures, not production).

## Ordering and authorization

- Permission/membership dependencies run first, so unauthorized callers get `403`/`404`, not a
  rate-limit oracle.
- Callback rate limiting runs before HMAC verification to absorb unauthenticated floods.
- Upload checks the per-user limit and then the per-organization hourly quota.
- A rejected request still increments the counter; the window resets at `window_start + window`.

## Cleanup

`RateLimiter.prune(now)` deletes rows with `expires_at < now`. It is not scheduled yet; task 5.4/6.x
can run it from a durable job.

## Failure behavior

The limiter fails closed if PostgreSQL is unavailable (the request errors rather than bypassing the
limit).

## Limitations

- Fixed windows allow a burst at a window boundary.
- Callback keys use the direct client IP; trusted-proxy/X-Forwarded-For handling is not configured.
- Login limiting is IP+email, so distributed credential stuffing across emails is only partially
  mitigated.
- Shared counters add one database write per checked action.
- Demo-session quotas are still task 5.4.
- No automatic retention job is scheduled for counters yet.
- Frontend/API docs do not yet display quota usage.

## Tests

`apps/api/tests/test_rate_limits.py` covers shared counters, hashed keys, window reset, disabled
mode, `Retry-After`, upload organization quota, process/review/integration/execution limits and
callback limiting before authentication.
