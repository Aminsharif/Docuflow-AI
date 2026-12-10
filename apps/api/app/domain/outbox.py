"""Outbox event constants."""

OUTBOX_STATUSES = ("pending", "dispatching", "dispatched", "failed", "dead_letter")
OUTBOX_PENDING = "pending"
OUTBOX_DISPATCHING = "dispatching"
OUTBOX_DISPATCHED = "dispatched"
OUTBOX_FAILED = "failed"
OUTBOX_DEAD_LETTER = "dead_letter"
