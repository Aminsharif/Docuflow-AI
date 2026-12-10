"""Versioned invoice extraction schemas."""

import math
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

SCHEMA_VERSION: Literal["1.0"] = "1.0"
_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")


def _to_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Boolean is not a decimal value.")
    if isinstance(value, Decimal):
        parsed = value
    elif isinstance(value, int):
        parsed = Decimal(value)
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Decimal must be finite.")
        parsed = Decimal(str(value))
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("Decimal must not be blank.")
        try:
            parsed = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError("Invalid decimal value.") from exc
    else:
        raise ValueError("Unsupported decimal value.")

    if not parsed.is_finite():
        raise ValueError("Decimal must be finite.")
    return parsed


def _to_currency(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Currency must be a string.")
    code = value.strip().upper()
    if not _CURRENCY_PATTERN.fullmatch(code):
        raise ValueError("Currency must be a three-letter ISO 4217 code.")
    return code


DecimalValue = Annotated[Decimal | None, BeforeValidator(_to_decimal)]
CurrencyCode = Annotated[str | None, BeforeValidator(_to_currency)]


class DocumentType(StrEnum):
    INVOICE = "invoice"
    CREDIT_NOTE = "credit_note"
    UNKNOWN = "unknown"


class VendorV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    address: str | None = None
    tax_id: str | None = None


class InvoiceLineItemV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str | None = None
    quantity: DecimalValue = None
    unit_price: DecimalValue = None
    tax_rate: DecimalValue = None
    line_total: DecimalValue = None


class InvoicePayloadV1(BaseModel):
    """Fields the extraction model is asked to return."""

    model_config = ConfigDict(extra="forbid")

    document_type: DocumentType = DocumentType.UNKNOWN
    vendor: VendorV1 = Field(default_factory=VendorV1)
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    purchase_order_number: str | None = None
    currency: CurrencyCode = None
    subtotal: DecimalValue = None
    discount_total: DecimalValue = None
    tax_total: DecimalValue = None
    total: DecimalValue = None
    payment_terms: str | None = None
    line_items: list[InvoiceLineItemV1] = Field(default_factory=list)


class ExtractionMetadataV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str
    model: str
    schema_version: Literal["1.0"] = SCHEMA_VERSION
    processed_at: datetime
    page_count: int = Field(ge=0)


class InvoiceExtractionV1(InvoicePayloadV1):
    extraction_metadata: ExtractionMetadataV1
