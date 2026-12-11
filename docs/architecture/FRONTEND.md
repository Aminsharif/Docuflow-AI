# Frontend Architecture (Next.js)

Phase 3.7 adds the document list and document detail review screen. It builds on the Phase 1.6
scaffold: authentication, an organization switcher and a dashboard.

## Stack

| Concern | Choice |
|---|---|
| Framework | Next.js 16 App Router (Turbopack build) |
| Language | TypeScript 5.9, strict mode |
| Styling | Tailwind CSS 4 + a small shadcn/ui-style component set |
| Icons | lucide-react |
| Tests | Vitest 5 + React Testing Library + jsdom |
| Lint/format | ESLint 10 (`eslint-config-next`) + Prettier with the Tailwind plugin |

## Structure

```text
apps/web/
  app/
    (auth)/login, (auth)/register, (auth)/layout.tsx
    (app)/dashboard, (app)/documents, (app)/documents/[documentId],
    (app)/approvals, (app)/activity, (app)/layout.tsx
    layout.tsx, page.tsx, globals.css
  components/
    activity/        audit timeline
    approvals/       decision queue cards
    auth/            login/register forms (presentational + submit callback)
    documents/       status badge, invoice editor, actions, validation, history
    layout/          app shell and organization switcher
    organizations/   create-organization form
    providers/       session and organization contexts
    ui/              button, input, label, card, alert, badge, select, textarea, spinner
  lib/api/           client singleton + type re-exports
  tests/             component tests and Vitest setup

packages/api-client/
  openapi.json                 committed FastAPI schema snapshot
  src/generated/schema.d.ts    generated types (do not edit)
  src/client.ts                curated fetch/CSRF/error wrapper
  src/index.ts                 public exports
```

## Routing and guards

- `/` redirects to `/dashboard`.
- `(auth)` routes render a split brand/form layout without the app shell.
- `(app)` routes are wrapped in `AppShell`, which redirects unauthenticated users to `/login`
  and shows a retry state if the API is unreachable.
- **The client guard is only a UX measure.** The API remains the authorization authority; every
  request is checked server-side. Never treat hidden UI as a security control.

## Session and CSRF flow

1. `SessionProvider` calls `GET /api/v1/users/me` on mount; a `401` means signed out.
2. The API client (`packages/api-client`, generated from OpenAPI) sends
   `credentials: "same-origin"` and uses the Next rewrite `/api/*` → `API_ORIGIN` so cookies are
   first-party.
3. For POST/PATCH/DELETE, the client first calls `GET /api/v1/auth/csrf`, reads the
   `docuflow_csrf` cookie, and sends it as `X-CSRF-Token`.
4. Login/registration call the API, refresh the session, and navigate to `/dashboard`.
5. Logout revokes the server session, clears cookies, and returns to `/login`.

The CSRF cookie is intentionally readable by JavaScript (double-submit pattern). The session
cookie is HttpOnly and is never read by the client.

## Organization context

`OrganizationProvider` (only mounted inside the authenticated shell):

- lists the user's organizations;
- resolves `GET /organizations/current`;
- if no active organization is set and memberships exist, switches to the first one;
- exposes `selectOrganization` and `createOrganization`.

Switching is a `POST /organizations/{id}/switch`; the API re-validates membership and sets the
`docuflow_org` cookie. The cookie is a UI hint and is never trusted for authorization.

## Documents

`/documents` lists up to 50 documents for the active organization with an optional status filter
and links to the detail page. The list is client-rendered through the typed API client.

`/documents/[documentId]` loads, in parallel after the document:

- `GET /documents/{id}/invoice` (409 means extraction has not produced an invoice);
- `GET /documents/{id}/validation`;
- `GET /documents/{id}/extractions` (latest 20);
- `POST /documents/{id}/download-url`.

The page shows:

- **Source preview:** an iframe using a presigned URL when configured, or the authenticated
  `/content?disposition=inline` endpoint for local storage.
- **Invoice editor:** normalized fields and line items with add/remove, a change reason, and
  optimistic concurrency. A `409 version_conflict` shows a conflict banner with a reload action
  instead of overwriting.
- **Actions:** queue/retry processing, submit, approve or reject according to document status and
  the current organization role. Decision comments are supported.
- **Validation panel:** error/warning/info counts, rule code, field path, expected/actual and a
  revalidate action for permitted roles.
- **Processing history:** extraction provider/model, page count, times and sanitized errors.

After a save or review action the page refreshes the invoice, validation and history. Mutations
always go through the API; hiding a button is not treated as authorization.

## Approvals queue

`/approvals` is available to Owner, Admin and Approver. It lists documents for the active
organization with status, search, pagination and oldest-first pending ordering. Each card shows the
vendor, invoice number and total, links to the review page, and supports approve/reject with an
optional comment. A stale version shows the API error and refreshes the queue.

## Activity

`/activity` is available to Owner, Admin, Reviewer and Approver. It renders the audit timeline with
actor, action, timestamp, document link and decision comments, with an action filter and
pagination. Invoice `field_changes` are not part of this timeline yet.

## Design system

- Navy (`#0b1f3a`) primary, white/slate surfaces, restrained blue accents.
- CSS variables in `app/globals.css` map to Tailwind 4 theme tokens (`bg-primary`,
  `text-muted-foreground`, `border-input`, `ring-ring`, …).
- Components follow shadcn conventions (`class-variance-authority`, `clsx`,
  `tailwind-merge`) and are local source files, not a runtime dependency.
- Status is communicated with text/badges, not colour alone.
- Focus-visible rings, labels, `aria-busy`, `aria-current`, `role="alert"`, table captions,
  accessible line-item labels and a skip link are included.

## Testing

```bash
npm run test --workspace @docuflow/web
npm run typecheck --workspace @docuflow/web
npm run lint --workspace @docuflow/web
npm run build --workspace @docuflow/web
npm run test --workspace @docuflow/api-client
```

Implemented component tests: button interaction/disabled state, login form submission and API
error display/validation messaging, organization switcher selection/empty state, invoice editor
save/conflict/read-only states, validation panel counts/revalidate, document action role/state
gating, approvals queue decisions/empty/error states, and activity timeline rendering. The API
client package adds twelve tests for CSRF bootstrapping, error envelopes, 204 responses, network
failures, document filters, invoice PATCH, review decisions, extraction history, approvals filters
and audit filters.

## Configuration

`apps/web/.env.example`:

| Variable | Purpose |
|---|---|
| `API_ORIGIN` | Server-side FastAPI origin for Next rewrites (default `http://127.0.0.1:8000`) |
| `NEXT_PUBLIC_API_BASE_URL` | Browser API path (default `/api/v1`) |
| `NEXT_PUBLIC_CSRF_COOKIE_NAME` | Must match `CSRF_COOKIE_NAME` in the API (default `docuflow_csrf`) |

Next reads `.env*` from `apps/web`, not the repository root.

## Known limitations

- No server-side session guard or server-rendered data fetching; pages hydrate client-side.
- Playwright E2E coverage exists, but it uses API setup for screens that do not exist yet.
- Automation navigation remains a disabled placeholder; execution history has no UI yet.
- There is no upload UI yet; documents are uploaded through the API.
- Document pages do not poll; users refresh manually after queued processing.
- Activity covers review actions only, not field edits.
- No dark mode, internationalisation, or offline behaviour.
- The API contract is generated from FastAPI/OpenAPI into `packages/api-client`; committed
  generated files can drift until the CI check in task 1.9.
- Source preview depends on browser PDF support and the configured storage adapter.
