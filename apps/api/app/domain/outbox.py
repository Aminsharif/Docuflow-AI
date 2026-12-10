"""Outbox event constants."""

OUTBOX_STATUSES = ("pending", "dispatching", "dispatched", "failed")
OUTBOX_PENDING = "pending"
OUTBOX_DISPATCHING = "dispatching"
OUTBOX_DISPATCHED = "dispatched"
OUTBOX_FAILED = "failed"
