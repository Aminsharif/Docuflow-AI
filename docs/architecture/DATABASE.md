# Database Architecture

PostgreSQL is the source of truth for DocuFlow AI. This document describes the Phase 1
foundation schema, conventions and migration workflow. Document, invoice, validation,
approval, outbox and audit tables are added in later phases.

## Conventions

| Rule | Implementation |
|---|---|
| Primary keys | UUID (`gen_random_uuid()` semantics provided by the application) |
| Timestamps | `TIMESTAMPTZ`, stored in UTC; the application engine sets `timezone=UTC` |
| Money (later phases) | `NUMERIC(18,4)`, Python `Decimal`, strings in JSON — never floats |
| Tenant ownership | Every tenant table carries `organization_id` (enforced from Phase 1.5) |
| Naming | Explicit metadata naming convention (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`) |
| Enums | `VARCHAR` + `CHECK` constraints instead of PostgreSQL enum types (simpler migrations) |
| Schema changes | Alembic only; no manual production edits |

## Phase 1 tables

```text
users 1───* organization_members *───1 organizations
  │                                      │
  │                                      └──* invitations
  └──* sessions
```

### `users`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `email` | varchar(320) | Unique; application normalizes to lowercase |
| `password_hash` | varchar(255) | Argon2id hash (Phase 1.4) |
| `display_name` | varchar(120) | |
| `email_verified_at` | timestamptz | Nullable |
| `status` | varchar(20) | `active` / `suspended` (CHECK) |
| `created_at`, `updated_at` | timestamptz | DB defaults |

### `organizations`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `name` | varchar(200) | |
| `slug` | varchar(80) | Unique |
| `default_currency` | varchar(3) | Default `USD`, length CHECK |
| `settings_json` | jsonb | Default `{}` |
| `created_at`, `updated_at` | timestamptz | |

### `organization_members`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `organization_id` | UUID | FK → organizations, ON DELETE CASCADE, indexed |
| `user_id` | UUID | FK → users, ON DELETE CASCADE, indexed |
| `role` | varchar(20) | `owner`, `admin`, `reviewer`, `approver`, `viewer` (CHECK) |
| `status` | varchar(20) | `active` / `suspended` (CHECK) |
| `joined_at` | timestamptz | Nullable |
| `created_at`, `updated_at` | timestamptz | |

Constraint: `UNIQUE (organization_id, user_id)` — one membership per user per organization.

### `sessions`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `user_id` | UUID | FK → users, ON DELETE CASCADE, indexed |
| `token_hash` | varchar(64) | Unique SHA-256 of the opaque session token |
| `user_agent` | varchar(512) | Truncated; nullable |
| `ip_hash` | varchar(64) | Hashed; nullable |
| `created_at` | timestamptz | |
| `last_used_at`, `revoked_at` | timestamptz | Nullable |
| `expires_at` | timestamptz | Indexed |

Raw session tokens are never stored.

### `invitations`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `organization_id` | UUID | FK → organizations, ON DELETE CASCADE |
| `email` | varchar(320) | Normalized |
| `role` | varchar(20) | `admin`, `reviewer`, `approver`, `viewer` (owner cannot be invited) |
| `token_hash` | varchar(64) | Unique |
| `created_by` | UUID | FK → users, ON DELETE SET NULL |
| `created_at` | timestamptz | |
| `expires_at` | timestamptz | Indexed; CHECK `expires_at > created_at` |
| `accepted_at` | timestamptz | Nullable; single use enforced in the service layer |

Index: `(organization_id, email)` for pending-invitation lookups.

## Phase 2 tables

### `documents`

Added by migration `cdaa30965662` (Phase 2.2).

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `organization_id` | UUID | FK → organizations, ON DELETE CASCADE |
| `uploaded_by` | UUID | FK → users, ON DELETE SET NULL, nullable |
| `storage_key` | varchar(255) | Unique random object key; never exposed by the API |
| `filename` | varchar(255) | Sanitized original filename for display |
| `mime_type` | varchar(100) | Detected type (PDF/JPEG/PNG) |
| `size_bytes` | bigint | CHECK > 0 |
| `checksum` | varchar(64) | SHA-256 hex |
| `page_count` | integer | CHECK > 0; images count as 1 |
| `status` | varchar(32) | Lifecycle value; default `uploaded`; `deleting` is a tombstone hidden from reads |
| `version` | integer | Optimistic concurrency, default 1 |
| `created_at`, `updated_at` | timestamptz | UTC |

Checks: allowed document statuses (including future states), positive size and page count.

Indexes: `(organization_id, created_at)` for lists and `(organization_id, checksum)` for future
duplicate-candidate detection.

### `jobs`

Added by migration `33f49f81c4d7` (Phase 2.4).

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `type` | varchar(100) | Handler key |
| `payload_json` | JSONB | Identifiers only, default `{}` |
| `status` | varchar(20) | `pending`, `running`, `succeeded`, `failed` (CHECK) |
| `attempts` | integer | Incremented on claim; CHECK ≥ 0 |
| `max_attempts` | integer | CHECK > 0 |
| `available_at` | timestamptz | Earliest claim time |
| `locked_at`, `locked_by` | timestamptz / varchar(100) | Worker lease |
| `last_error` | varchar(1000) | Sanitized failure summary |
| `dedupe_key` | varchar(255) | Optional single-flight key |
| `created_at`, `updated_at` | timestamptz | UTC |

Indexes: `(status, available_at)` for SKIP LOCKED claiming, plus the partial unique index
`uq_jobs_active_dedupe_key(dedupe_key)` for `pending`/`running` jobs.

### `extraction_runs`

Added by migration `aabdaf10a7ad` (Phase 2.7).

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `document_id` | UUID | FK → documents, ON DELETE CASCADE |
| `provider`, `model` | varchar | Provider metadata |
| `schema_version` | varchar(20) | Extraction schema version |
| `status` | varchar(20) | `running`, `succeeded`, `failed` (CHECK) |
| `page_count` | integer | CHECK ≥ 0 |
| `raw_result_reference` | varchar(255) | Reserved for opt-in raw output in private storage; not populated |
| `error_code`, `error_message` | varchar | Sanitized failure |
| `started_at`, `completed_at` | timestamptz | Run timing |
| `created_at`, `updated_at` | timestamptz | UTC |

Index: `(document_id, created_at)`.

### `invoices`

One normalized invoice per document, updated on reprocessing (version increments).

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `organization_id` | UUID | FK → organizations, CASCADE |
| `document_id` | UUID | FK → documents, CASCADE, **UNIQUE** |
| `extraction_run_id` | UUID | FK → extraction_runs, SET NULL |
| `document_type` | varchar(20) | `invoice`, `credit_note`, `unknown` (CHECK) |
| `vendor_name`, `vendor_address`, `vendor_tax_id` | varchar | Nullable |
| `invoice_number`, `purchase_order_number` | varchar | Nullable |
| `invoice_date`, `due_date` | date | Nullable |
| `currency` | varchar(3) | CHECK null or length 3 |
| `subtotal`, `discount_total`, `tax_total`, `total` | NUMERIC(18,4) | Decimal only |
| `payment_terms` | varchar(500) | Nullable |
| `version` | integer | Starts at 1; increments on re-extraction |
| `created_at`, `updated_at` | timestamptz | UTC |

Index: `(organization_id, created_at)`.

### `invoice_items`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `invoice_id` | UUID | FK → invoices, CASCADE, indexed |
| `position` | integer | 1-based; CHECK > 0; unique per invoice |
| `description` | varchar(500) | Nullable |
| `quantity`, `tax_rate` | NUMERIC(18,6) | Nullable |
| `unit_price`, `line_total` | NUMERIC(18,4) | Nullable |
| `created_at`, `updated_at` | timestamptz | UTC |

## Phase 3 tables

### `validation_results`

Added by migration `aa61a7175396` (Phase 3.2). Stores the latest validation run for a document;
revalidation deletes and replaces these rows.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `document_id` | UUID | FK → documents, CASCADE |
| `invoice_id` | UUID | FK → invoices, CASCADE |
| `rule_code` | varchar(100) | Stable rule identifier |
| `severity` | varchar(20) | `info`, `warning`, `error` (CHECK) |
| `message` | varchar(1000) | Human-readable explanation |
| `field_path` | varchar(255) | Nullable; invoice or line-item path |
| `expected`, `actual` | varchar(500) | Nullable; rendered decimal/date values |
| `details_json` | JSONB | Rule-specific context, default `{}` |
| `rule_version` | varchar(20) | Rule contract version |
| `created_at` | timestamptz | UTC |

Index: `(document_id, created_at)` for ordered reads.

### `field_changes`

Added by migration `ac58c178059b` (Phase 3.3). One row per material invoice edit.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `document_id` | UUID | FK → documents, CASCADE |
| `field_path` | varchar(255) | `total`, `invoice_date`, `line_items[1].unit_price`, … |
| `old_value_json`, `new_value_json` | JSONB | Nullable; decimals stored as strings, dates as ISO |
| `actor_user_id` | UUID | FK → users, SET NULL |
| `reason` | varchar(500) | Optional reviewer reason |
| `created_at` | timestamptz | UTC |

Index: `(document_id, created_at)`.

### `approvals`

Added by migration `8390138f09c6` (Phase 3.5). One row per approve/reject decision.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `document_id` | UUID | FK → documents, CASCADE |
| `invoice_version` | integer | Snapshot of the invoice version at decision time; CHECK ≥ 1 |
| `decision` | varchar(20) | `approved`, `rejected` (CHECK) |
| `actor_user_id` | UUID | FK → users, SET NULL |
| `comment` | varchar(2000) | Optional decision comment |
| `created_at` | timestamptz | UTC |

Index: `(document_id, created_at)`.

### `idempotency_keys`

Added by migration `8390138f09c6` (Phase 3.5). Scoped replay records for review actions.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `organization_id` | UUID | FK → organizations, CASCADE |
| `key` | varchar(200) | Client `Idempotency-Key` |
| `operation` | varchar(100) | e.g. `documents.approve` |
| `response_reference` | varchar(255) | `document:{id}` |
| `response_json` | JSONB | Stored response body for exact replay |
| `expires_at` | timestamptz | 24-hour replay window |
| `created_at` | timestamptz | UTC |

Unique: `(organization_id, key)`. Index: `(expires_at)`.

### `audit_logs`

Added by migration `f89fb6a7f0c5` (Phase 3.6). Review actions append an audit entry in the same
transaction.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `organization_id` | UUID | FK → organizations, CASCADE |
| `actor_type` | varchar(20) | `user`, `system` (CHECK) |
| `actor_id` | UUID | Nullable actor identifier |
| `action` | varchar(100) | `document.submitted_for_approval`, `document.approved`, `document.rejected` |
| `resource_type` | varchar(50) | `document` |
| `resource_id` | UUID | Nullable resource identifier |
| `metadata_json` | JSONB | Decision, invoice version, comment, target status |
| `request_id` | varchar(100) | Nullable request correlation id |
| `created_at` | timestamptz | UTC |

Indexes: `(organization_id, created_at)`, `(resource_type, resource_id)`.

### `outbox_events`

Added by migration `f89fb6a7f0c5` (Phase 3.6). Approve/reject inserts a pending event in the same
transaction. Dispatch is implemented in Phase 4.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `organization_id` | UUID | FK → organizations, CASCADE |
| `aggregate_type` | varchar(50) | `document` |
| `aggregate_id` | UUID | Document id |
| `event_type` | varchar(100) | `document.approved`, `document.rejected` |
| `payload_json` | JSONB | Document/invoice versions, decision, actor, comment |
| `status` | varchar(20) | `pending`, `dispatching`, `dispatched`, `failed`, `dead_letter` (CHECK) |
| `attempts` | integer | CHECK ≥ 0 |
| `available_at` | timestamptz | Earliest dispatch time |
| `locked_at`, `locked_by` | timestamptz / varchar(100) | Dispatcher claim (task 4.2) |
| `last_error` | varchar(1000) | Sanitized last dispatch failure |
| `created_at` | timestamptz | UTC |

Index: `(status, available_at)`.

## Phase 4 tables

### `integrations`

Added by migration `9e3ec75a6143` (Phase 4.1). Organization-scoped n8n connection configuration
with encrypted secrets.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `organization_id` | UUID | FK → organizations, CASCADE |
| `type` | varchar(50) | `n8n` (CHECK) |
| `name` | varchar(100) | Unique per organization |
| `encrypted_config_reference` | text | AES-GCM ciphertext of webhook URL and signing secret |
| `status` | varchar(20) | `unverified`, `active`, `error`, `disabled` (CHECK) |
| `last_tested_at` | timestamptz | Last connection test |
| `last_test_error` | varchar(500) | Sanitized failure summary, never a secret |
| `created_at`, `updated_at` | timestamptz | UTC |

Unique: `(organization_id, name)`.

### `workflow_executions`

Added by migration `ac988b884443` (Phase 4.5). One row per outbox event, tracking delivery and
callback state.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `organization_id` | UUID | FK → organizations, CASCADE |
| `outbox_event_id` | UUID | FK → outbox_events, CASCADE, **UNIQUE** |
| `integration_id` | UUID | FK → integrations, SET NULL |
| `external_execution_id` | varchar(255) | n8n execution reference |
| `status` | varchar(30) | pending/dispatched/running/succeeded/failed/timed_out/retry_scheduled (CHECK) |
| `attempt` | integer | CHECK ≥ 1; monotonic outbound delivery identity, never reset by manual retry |
| `response_summary` | JSONB | Allowlisted, sanitized callback/dispatch summary |
| `started_at`, `finished_at` | timestamptz | Delivery/callback timing |
| `created_at`, `updated_at` | timestamptz | UTC |

Indexes: `(organization_id, created_at)`, `(status)`.

### `demo_sessions`

Added by migration `2c08604ea6ff` (Phase 5.4). Short-lived public demo sessions with prepared
fixtures.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK |
| `user_id` | UUID | FK → users, CASCADE |
| `organization_id` | UUID | FK → organizations, CASCADE |
| `session_id` | UUID | FK → sessions, CASCADE, **UNIQUE** |
| `token_hash` | varchar(64) | SHA-256 token hash, **UNIQUE** |
| `status` | varchar(20) | active/expired/closed (CHECK) |
| `quota_json` | JSONB | Per-action limits and usage counters |
| `created_at` | timestamptz | UTC |
| `expires_at` | timestamptz | Demo expiry and cleanup cutoff |

Indexes: `(expires_at)`, `(organization_id)`, `(user_id)`.

## Local setup

The local PostgreSQL 18 instance hosts two dedicated databases:

- `docuflow_dev` — development
- `docuflow_test` — automated tests (owned by the app role)

Both are accessed by the least-privilege role `docuflow_app`, which is **not** a superuser
and cannot create databases or roles. Credentials live only in the git-ignored `.env`;
`.env.example` contains placeholders.

## Migration workflow

Run from `apps/api`:

```bash
uv run alembic upgrade head          # apply
uv run alembic current               # show revision
uv run alembic downgrade -1          # one step back (review before use)
uv run alembic revision --autogenerate -m "describe change"
```

- Every schema change requires a reviewed migration.
- Migrations run as the application role; no manual schema edits.
- Tests apply migrations to `docuflow_test` and exercise a full downgrade/upgrade round trip.
- Per-test isolation uses an outer transaction plus a savepoint, rolled back after each test.

## Deferred tables

No additional Release 1 tables are planned beyond the future Release 1.1 operational-hardening
scope.
