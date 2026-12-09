# ADR-0003 — PostgreSQL-backed durable jobs and outbox

- **Status:** Proposed
- **Date:** 2026-12-09
- **Related:** Master plan §7.4, §8, §9, §17; product rules 6–7

## Context

Extraction and webhook delivery must survive process restarts and concurrent workers. The plan
forbids Redis/Kafka/Celery for the MVP and requires a transactional outbox for approval events
with `FOR UPDATE SKIP LOCKED`-style claiming.

## Decision

Use PostgreSQL as the only queue:

- `jobs` table for general durable work (extraction, cleanup, demo expiry).
- `outbox_events` table for domain events written in the same transaction as the state change.
- `workflow_executions` records delivery attempts and outcomes.
- Claiming uses `SELECT ... FOR UPDATE SKIP LOCKED` inside a short transaction, then sets
  `locked_by`, `locked_at`, and a lease expiry.
- Retries use bounded exponential backoff with jitter and `available_at`; exhausted jobs move to
  a terminal `failed`/dead-letter state, never deleted silently.
- Idempotency is enforced by stable event IDs and unique constraints; handlers must be safe to
  run twice.

## Alternatives considered

1. **Celery + Redis/RabbitMQ** — mature, but adds infrastructure the plan explicitly avoids at
   MVP scale and on a constrained VPS.
2. **PostgreSQL LISTEN/NOTIFY** — useful for latency, but notifications are not durable; would be
   an optimisation layered on top, not the source of truth.
3. **n8n as the job runner** — violates the rule that n8n is not core business state.

## Consequences

- Worker throughput is bounded by database capacity; adequate for the documented 100–1,500
  docs/month target.
- Long-running work must respect leases; lease renewal is required for large PDFs.
- Job tables need indexes on `(status, available_at)` and partial indexes for pending claims.
- Backup/restore automatically covers the queue and outbox.

## Open questions

- Lease duration and heartbeat strategy for extraction jobs (start: 5 minutes, heartbeat every
  60 s).
- Retention period for completed/failed job rows (start: 30 days, documented).
