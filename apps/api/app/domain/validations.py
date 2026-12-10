"""Validation severity and persistence constants."""

from app.validation.base import ValidationSeverity

VALIDATION_SEVERITIES = tuple(severity.value for severity in ValidationSeverity)
