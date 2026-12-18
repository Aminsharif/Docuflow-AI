# Public Demo Mode

- **Status:** Implemented
- **Date:** 2026-12-11
- **Task:** Phase 5.4
- **Related:** ADR-0010, master plan §13, `docs/security/SECURITY.md`

The public demo is an isolated, pre-seeded invoice workspace. It uses the real review and approval
code, but it cannot upload files, call AI providers, configure integrations or send external
requests.

## Session model

Each `POST /api/v1/demo/sessions` call creates:

- a unique demo user (`demo+<random>@demo.example.com`);
- a unique organization with `settings_json.demo = true`;
- an owner membership for the demo user;
- a normal opaque browser session;
- a `demo_sessions` row with the session id, SHA-256 token hash, expiry, status and quota counters.

The normal session and demo session share the same expiry. The browser receives the regular
HttpOnly session cookie and CSRF cookie, so existing authorization dependencies apply without a
separate demo auth path.

Default lifetime is 60 minutes (`DEMO_SESSION_TTL_MINUTES`).

## Prepared fixtures

The demo seeds three fictional invoices, so no live AI or OCR cost is incurred:

| Fixture | Purpose | State |
|---|---|---|
| `demo-clean-invoice.pdf` | Valid invoice, all required fields and matching totals | `pending_approval` |
| `demo-missing-field-invoice.pdf` | Missing invoice number | `review_required` |
| `demo-arithmetic-invoice.pdf` | Subtotal + tax does not match total | `review_required` |

Each fixture includes a real local PDF object, extraction run, normalized invoice, line item and
deterministic validation results. Validation uses the production rule engine.

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/demo/sessions` | Create an isolated demo session and set cookies |
| `GET` | `/api/v1/demo/session` | Read active demo expiry, quota limits and usage |

`POST /demo/sessions` is public but CSRF-protected and IP rate-limited. `GET /demo/session` requires
the demo browser session.

## Restrictions

While a demo session is active:

| Action | Result | Code |
|---|---|---|
| Upload a document | `403` | `demo_upload_disabled` |
| Create another organization | `403` | `demo_organization_disabled` |
| Process or retry a document | `403` | `demo_processing_disabled` |
| Create/update/test an integration | `403` | `demo_integrations_disabled` |
| Retry a workflow execution | `403` | `demo_automation_disabled` |
| Delete a prepared fixture | `403` | `demo_action_disabled` |
| Exceed revalidate/review/approval quota | `429` | `demo_quota_exceeded` |

`DEMO_UPLOAD_QUOTA` is intentionally not configurable: uploads are always blocked in the public
demo because malware scanning and parser isolation are not implemented.

## Quotas

Live limits and usage are stored in `demo_sessions.quota_json`:

```json
{
  "limits": {
    "upload": 0,
    "revalidate": 10,
    "review": 20,
    "approval": 5
  },
  "usage": {
    "upload": 0,
    "revalidate": 0,
    "review": 0,
    "approval": 0
  }
}
```

Quota increments use a row lock. Reaching a limit returns `429` with the action, limit and usage in
the error details.

## Sandbox automation

Approval still writes the normal approval, audit and outbox records. The outbox dispatcher detects
the demo organization flag and completes the event with a simulated execution:

```json
{
  "sandbox": true,
  "message": "Simulated sandbox action. No external system was called."
}
```

No active integration is required, and no HTTP request is made for a demo organization.

## Cleanup

`DemoService.cleanup_expired()`:

1. claims expired demo sessions with `FOR UPDATE SKIP LOCKED`;
2. verifies the organization is actually flagged as demo;
3. records the documents' storage keys and deletes the demo organization and user, cascading
   documents, sessions and workflow rows;
4. commits the database transaction, then deletes the stored PDF objects.

The worker runs `DemoCleanup` at `DEMO_CLEANUP_INTERVAL_SECONDS` (default 300). Cleanup failures are
logged and retried on the next interval. A storage failure after the database commit leaves an
unreferenced demo object and is logged for operator cleanup; the live database never points at a
deleted object.

## Web entry point

- `/demo` — public page with sandbox rules and a “Start sandbox demo” button.
- Login page links to the demo.
- The app shell shows a persistent sandbox banner while the active organization has
  `is_demo = true`.

## Tests

`apps/api/tests/test_demo.py` covers:

- demo disabled by default;
- isolated fixtures and validation findings;
- upload, organization, processing and integration blocks;
- review/approval quotas;
- demo creation rate limiting;
- separation from a real tenant;
- expiry and cleanup of database rows and stored objects;
- simulated automation with zero HTTP calls.

## Limitations

- Fixtures are pre-seeded; the demo does not demonstrate live AI extraction.
- Notifications are not implemented.
- Cleanup is periodic, not immediate on expiry.
- Demo analytics are limited to structured logs with aggregate counts; no separate analytics table
  exists.
- Malware scanning/parser isolation are still required before enabling arbitrary public uploads.
