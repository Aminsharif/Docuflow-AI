"""Workflow execution states."""

WORKFLOW_EXECUTION_STATUSES = (
    "pending",
    "dispatched",
    "running",
    "succeeded",
    "failed",
    "timed_out",
    "retry_scheduled",
)

TERMINAL_WORKFLOW_STATUSES = frozenset({"succeeded", "failed", "timed_out"})
