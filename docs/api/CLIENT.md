# Typed API Client

`packages/api-client` is the single typed client for the DocuFlow API. It is generated from the
FastAPI OpenAPI schema and consumed by `apps/web`.

## Pipeline

```bash
make openapi
```

Equivalent commands:

```bash
cd apps/api
uv run python -m scripts.export_openapi          # writes packages/api-client/openapi.json
cd ../..
npm run generate:api                              # regenerates src/generated/schema.d.ts
npm run typecheck --workspace @docuflow/api-client
```

| File | Role |
|---|---|
| `apps/api/scripts/export_openapi.py` | Builds the FastAPI app and dumps `app.openapi()` deterministically (sorted keys) |
| `packages/api-client/openapi.json` | Committed contract snapshot for review and regeneration |
| `packages/api-client/src/generated/schema.d.ts` | Committed `openapi-typescript` output (types only) |
| `packages/api-client/src/client.ts` | Curated runtime wrapper: fetch, CSRF, errors, typed methods |
| `packages/api-client/src/index.ts` | Public exports |

The generated files are committed so CI and the web build do not need Python or a running API.
Regenerate and commit them whenever an API schema changes. The CI contract job fails when the
committed snapshot or generated types are stale.

## Public surface

```ts
import { createApiClient, ApiError, getErrorMessage } from "@docuflow/api-client";

const api = createApiClient({
  baseUrl: "/api/v1",
  csrfCookieName: "docuflow_csrf",
});

const user = await api.auth.me();
const organizations = await api.organizations.list();
const created = await api.organizations.create({ name: "Acme Supplies" });
const documents = await api.documents.list(created.id, { status: "review_required" });
const invoice = await api.invoices.get(documents.items[0].id);
await api.invoices.update(invoice.document_id, { version: invoice.version, total: "105.00" });
await api.reviews.approve(invoice.document_id, 4, "Checked against the source");
const validation = await api.validations.get(invoice.document_id);
const runs = await api.extractions.list(invoice.document_id);
const queue = await api.approvals.list(created.id, { status: "pending_approval" });
const activity = await api.activity.list(created.id, { action: "document.approved" });
const integrations = await api.integrations.list(created.id);
```

| Group | Methods |
|---|---|
| `auth` | `me`, `login`, `register`, `logout`, `logoutAll` |
| `organizations` | `list`, `current`, `create`, `switch` |
| `documents` | `list`, `get`, `process`, `retry`, `downloadUrl` |
| `invoices` | `get`, `update` |
| `validations` | `get`, `revalidate` |
| `reviews` | `submit`, `approve`, `reject` |
| `extractions` | `list` |
| `approvals` | `list` |
| `activity` | `list` |
| `integrations` | `list`, `get`, `create`, `update`, `test` |
| `executions` | `list`, `get`, `retry` |

| Config | Default | Purpose |
|---|---|---|
| `baseUrl` | `/api/v1` | API base path (same-origin proxy) |
| `csrfCookieName` | `docuflow_csrf` | Double-submit cookie name |
| `fetchImpl` | global `fetch` | Injectable fetch for tests/runtimes |
| `onUnauthorized` | — | Called for any 401 response so the app can clear state and redirect to login |

Methods throw `ApiError` (`status`, `code`, `details`, `requestId`) for non-2xx responses and
network failures. `getErrorMessage` maps 422 to a safe generic message.

## CSRF and cookies

Every POST/PATCH/PUT/DELETE first calls `GET /auth/csrf`, reads the CSRF cookie, and sends
`X-CSRF-Token`. Requests use `credentials: "same-origin"`. The session cookie is HttpOnly and is
never touched by JavaScript.

## Curated types

Generated schemas describe the wire format. The wrapper curates a few ergonomics:

- `Organization.role` is narrowed to the five known roles instead of `string`.
- `CreateOrganizationInput` makes `default_currency` optional (the API default is `USD`).
- The error envelope is declared locally because FastAPI does not currently expose it as a
  response model.

Do not hand-edit `src/generated/schema.d.ts`; change the API schema and regenerate.

## Tests

```bash
npm run test --workspace @docuflow/api-client
```

Covered: current-user request, CSRF bootstrap and header injection, error-envelope mapping,
401 notification, 204 handling, validation messaging, network-failure mapping, list filters,
invoice PATCH, review decisions, extraction history, approvals filters, audit filters, integration
creation and execution retry.

## Known limitations

- Types are compile-time only; responses are not runtime-validated.
- The CI contract job fails when committed generated files do not match the current schema.
- The client targets browsers and same-origin cookies; it is not a server-side service client.
