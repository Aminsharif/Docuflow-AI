# Failure Scenario Suite

Task 4.7 verifies the outbox, signed delivery, callback and approval boundaries under failure and
replay. Tests are integration-level against PostgreSQL with mocked HTTP transports.

## Scenarios

| Scenario | Expected result | Test |
|---|---|---|
| Duplicate dispatch attempt | Event dispatched once; a second poll does not send again | `test_duplicate_dispatch_does_not_send_twice` |
| 4xx from n8n | Terminal `failed`; no retry | `test_4xx_is_terminal_and_not_retried` |
| 5xx from n8n | `pending` + `retry_scheduled`; retry succeeds with attempt 2 | `test_5xx_retries_then_succeeds` |
| Retries exhausted | Outbox `dead_letter`; execution `failed`; no further dispatch | `test_exhausted_retries_become_dead_letter` |
| Invalid callback signature | `401`; execution and document unchanged | `test_invalid_signature_is_rejected_without_state_change` |
| Replayed callback timestamp | `401`; execution and document unchanged | `test_replayed_timestamp_is_rejected` |
| Duplicate callback | Second call is idempotent `200`; one terminal outcome | `test_duplicate_callback_replay_is_idempotent` |
| Callback after failure | `409`; failed execution is not resurrected | `test_callback_after_failure_cannot_resurrect_execution` |
| Timed-out callback | Execution `timed_out`; approval remains `approved` | `test_timed_out_callback_preserves_approval` |
| n8n duplicate event ID | Workflow returns `200 duplicate` without reprocessing | `n8n/tests/wf-01-verification.test.mjs` |

Every backend scenario also asserts the document remains `approved`; automation failure or a late
callback never changes invoice approval state.

## Run

```bash
cd apps/api
uv run pytest tests/test_failure_scenarios.py

# Workflow-side duplicate delivery / signature checks
cd ../..
npm run test:n8n
```

## Guarantees demonstrated

- One event row and one stable event ID per approval decision.
- Automatic attempts are bounded; terminal/dead-letter states are explicit.
- HMAC signatures and ±300 s timestamps reject forged/replayed callbacks.
- Callback replay is idempotent; conflicting terminal outcomes are rejected.
- Callbacks update only `workflow_executions`.
- Document approval is independent of workflow execution state.

## Not covered yet

- Live n8n execution (workflow is importable but not activated here).
- Distributed n8n-side dedup (workflow static data is per instance).
- Callback timeout reaper for executions that never report.

Browser E2E coverage is documented in [`../testing/E2E.md`](../testing/E2E.md); some setup and the
automation execution-retry path still use API helpers even where the corresponding screens now
exist.
