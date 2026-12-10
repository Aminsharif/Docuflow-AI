"""Versioned invoice schema tests."""

from datetime import date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.extraction.schemas import (
    ExtractionMetadataV1,
    InvoiceExtractionV1,
    InvoicePayloadV1,
)

VALID_PAYLOAD = {
    "document_type": "invoice",
    "vendor": {"name": "Example Supplies Ltd", "address": None, "tax_id": "GB123"},
    "invoice_number": "DEMO-1001",
    "invoice_date": "2026-01-15",
    "due_date": "2026-02-14",
    "purchase_order_number": "PO-7",
    "currency": "usd",
    "subtotal": 100.0,
    "discount_total": None,
    "tax_total": "5.00",
    "total": "105.00",
    "payment_terms": "Net 30",
    "line_items": [
        {
            "description": "Widget",
            "quantity": 2,
            "unit_price": "50.00",
            "tax_rate": "5",
            "line_total": 100.0,
        }
    ],
}


def _metadata() -> ExtractionMetadataV1:
    return ExtractionMetadataV1(
        provider="openai",
        model="test-model",
        processed_at=datetime(2026, 12, 10, 0, 0),
        page_count=2,
    )


def test_schema_normalizes_decimals_dates_and_currency() -> None:
    extraction = InvoiceExtractionV1.model_validate(
        {**VALID_PAYLOAD, "extraction_metadata": _metadata().model_dump()}
    )

    assert extraction.currency == "USD"
    assert extraction.invoice_date == date(2026, 1, 15)
    assert extraction.subtotal == Decimal("100")
    assert extraction.tax_total == Decimal("5.00")
    assert extraction.total == Decimal("105.00")
    assert extraction.line_items[0].quantity == Decimal("2")
    assert extraction.line_items[0].unit_price == Decimal("50.00")
    assert extraction.extraction_metadata.schema_version == "1.0"
    assert extraction.extraction_metadata.page_count == 2


def test_blank_optional_fields_remain_null() -> None:
    payload = {
        **VALID_PAYLOAD,
        "invoice_number": None,
        "due_date": None,
        "payment_terms": None,
    }

    parsed = InvoicePayloadV1.model_validate(payload)

    assert parsed.invoice_number is None
    assert parsed.due_date is None
    assert parsed.payment_terms is None


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        InvoicePayloadV1.model_validate({**VALID_PAYLOAD, "unexpected": True})


def test_non_finite_decimals_are_rejected() -> None:
    with pytest.raises(ValidationError):
        InvoicePayloadV1.model_validate({**VALID_PAYLOAD, "total": float("nan")})


def test_invalid_currency_is_rejected() -> None:
    with pytest.raises(ValidationError):
        InvoicePayloadV1.model_validate({**VALID_PAYLOAD, "currency": "US"})


def test_blank_decimal_string_is_rejected() -> None:
    with pytest.raises(ValidationError):
        InvoicePayloadV1.model_validate({**VALID_PAYLOAD, "total": "  "})


def test_metadata_rejects_negative_page_count() -> None:
    with pytest.raises(ValidationError):
        ExtractionMetadataV1(
            provider="openai",
            model="test-model",
            processed_at=datetime(2026, 12, 10, 0, 0),
            page_count=-1,
        )
