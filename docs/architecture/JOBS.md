# Durable Jobs and Worker

Phase 2.4 adds a PostgreSQL-backed job queue. No Redis/Celery is used. Jobs survive restarts and
are claimed safely by concurrent workers.

## Table

`jobs` (migration `33f49f81c4d7`):

| Column | Purpose |
|---|---|
| `id` | UUID primary key |
| `type` | Handler key (`extract_invoice`, `delete_document`) |
| `payload_json` | JSONB payload; store identifiers only, never documents or secrets |
| `status` | `pending`, `running`, `succeeded`, `failed` |
| `attempts` | Incremented at claim time |
| `max_attempts` | Per-job retry ceiling |
| `available_at` | Earliest claim time (retry backoff) |
| `locked_at`, `locked_by` | Worker lease |
| `last_error` | Sanitized, truncated error summary |
| `dedupe_key` | Optional single-flight key, nullable |
| `created_at`, `updated_at` | UTC timestamps |

Indexes: `(status, available_at)` for claiming, plus the partial unique index
`uq_jobs_active_dedupe_key(dedupe_key) WHERE status IN ('pending', 'running')`.

## Single-flight jobs

An active job can be reused instead of inserting a duplicate. `enqueue_in_session` accepts an
optional `dedupe_key`; `extract_invoice` jobs derive `extract_invoice:<document_id>` automatically.
The insert uses `ON CONFLICT DO NOTHING` against the partial unique index and returns the existing
pending/running job when one exists. Once a job reaches a terminal state, the same key can be used
again for a later attempt.

The retry and process endpoints lock the document row before enqueueing, so concurrent requests
still produce one active extraction job.

## Claiming

Workers claim with a short transaction:

```sql
SELECT * FROM jobs
WHERE status = 'pending'
  AND available_at <= now()
  AND attempts < max_attempts
ORDER BY available_at, created_at
FOR UPDATE SKIP LOCKED
LIMIT 1;
```

The claim sets `running`, `locked_by`, `locked_at` and increments `attempts`, then commits before
the handler runs. Work is never performed while holding the row lock.

## Leases and recovery

- A claimed job has a lease (`JOB_LEASE_SECONDS`, default 300).
- While a handler is running, the queue renews the lease every third of the lease duration
  (`locked_at` refresh fenced by job id, worker id and attempt).
- If a worker crashes, `reclaim_expired()` runs at the start of each poll:
  - expired jobs with attempts remaining return to `pending` with `last_error=lease_expired`;
  - expired jobs with no attempts remaining become `failed`.
- Completion, failure and lease renewal all include the job's current attempt in their fencing
  condition, so a stale worker cannot overwrite a newer attempt.

## Retries and terminal failure

- On handler failure, the job is rescheduled with exponential backoff:
  `min(JOB_RETRY_MAX_SECONDS, JOB_RETRY_BASE_SECONDS * 2^(attempt-1))`, multiplied by 50–100%
  jitter.
- When `attempts >= max_attempts`, the job becomes `failed` (dead-letter equivalent).
- Unknown job types fail immediately rather than retrying forever.
- `last_error` is `ExceptionType: message`, newline-stripped and capped at 1000 characters.
  Payloads and document content are never written to errors.
- A successful handler commits its own work, then the queue marks the job `succeeded`.
- A registered terminal-failure handler receives the final failed job and error code in the same
  transaction as the job state change. It finalizes document status and failure outbox events for
  extraction attempts that exhaust retries or lose their lease. Immediate permanent failures keep
  the event already written by the processing service; the handler is idempotent per document
  version.

## Worker

`python -m app.workers.runner` (or the Compose `worker` service) builds the engine, storage, queue
and a registry containing `extract_invoice` and `delete_document`, then polls. If no work is
available it waits `JOB_POLL_INTERVAL_SECONDS` (default 2 s). SIGINT/SIGTERM stop the loop after the
current iteration.

```python
queue = JobQueue(
    session_factory,
    settings,
    registry,
    on_terminal_failure=handle_extraction_terminal_failure,
)
await queue.enqueue("extract_invoice", {"document_id": str(document.id)})
```

## Configuration

| Variable | Default |
|---|---|
| `JOB_POLL_INTERVAL_SECONDS` | 2 |
| `JOB_LEASE_SECONDS` | 300 |
| `JOB_MAX_ATTEMPTS` | 5 |
| `JOB_RETRY_BASE_SECONDS` | 5 |
| `JOB_RETRY_MAX_SECONDS` | 300 |

## Tests

`apps/api/tests/test_jobs.py` covers enqueue, single-flight reuse, success, SKIP LOCKED claiming
under a held row lock, two workers claiming different jobs, retry scheduling, exhausted attempts,
unknown types, lease reclaim, heartbeat renewal, terminal-failure hooks, expired-exhausted failure
and backoff bounds. `tests/test_worker.py` covers polling and graceful stop with an injected queue.

## Limitations

- The queue polls; there is no LISTEN/NOTIFY wake-up.
- Failed jobs are retained; no dead-letter UI or cleanup policy yet.
- No job metrics beyond structured logs.
