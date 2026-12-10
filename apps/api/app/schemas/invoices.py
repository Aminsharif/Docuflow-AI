"""Invoice read/update API schemas."""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_serializer, field_validator

from app.validation.base import format_decimal

DocumentTypeValue = Literal["invoice", "credit_note", "unknown"]
_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")


def _finite_decimal(value: Decimal) -> Decimal:
    if not value.is_finite():
        raise ValueError("Decimal values must be finite.")
    return value


FiniteDecimal = Annotated[Decimal, AfterValidator(_finite_decimal)]


class InvoiceItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int
    description: str | None
    quantity: Decimal | None
    unit_price: Decimal | None
    tax_rate: Decimal | None
    line_total: Decimal | None

    @field_serializer("quantity", "unit_price", "tax_rate", "line_total")
    def _serialize_decimal(self, value: Decimal | None) -> str | None:
        return format_decimal(value) if value is not None else None


class InvoiceResponse(BaseModel):
    id: UUID
    organization_id: UUID
    document_id: UUID
    document_type: str
    vendor_name: str | None
    vendor_address: str | None
    vendor_tax_id: str | None
    invoice_number: str | None
    invoice_date: date | None
    due_date: date | None
    purchase_order_number: str | None
    currency: str | None
    subtotal: Decimal | None
    discount_total: Decimal | None
    tax_total: Decimal | None
    total: Decimal | None
    payment_terms: str | None
    version: int
    created_at: datetime
    updated_at: datetime
    line_items: list[InvoiceItemResponse]

    @field_serializer("subtotal", "discount_total", "tax_total", "total")
    def _serialize_decimal(self, value: Decimal | None) -> str | None:
        return format_decimal(value) if value is not None else None


class InvoiceItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str | None = Field(default=None, max_length=500)
    quantity: FiniteDecimal | None = None
    unit_price: FiniteDecimal | None = None
    tax_rate: FiniteDecimal | None = None
    line_total: FiniteDecimal | None = None


class InvoiceUpdate(BaseModel):
    """Partial invoice edit.

    Only fields present in the request are applied. Sending ``null`` clears a
    nullable field. When ``line_items`` is present the whole list is replaced in
    the supplied order and positions are renumbered from 1.
    """

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    reason: str | None = Field(default=None, max_length=500)
    document_type: DocumentTypeValue | None = None
    vendor_name: str | None = Field(default=None, max_length=200)
    vendor_address: str | None = Field(default=None, max_length=500)
    vendor_tax_id: str | None = Field(default=None, max_length=100)
    invoice_number: str | None = Field(default=None, max_length=100)
    invoice_date: date | None = None
    due_date: date | None = None
    purchase_order_number: str | None = Field(default=None, max_length=100)
    currency: str | None = None
    subtotal: FiniteDecimal | None = None
    discount_total: FiniteDecimal | None = None
    tax_total: FiniteDecimal | None = None
    total: FiniteDecimal | None = None
    payment_terms: str | None = Field(default=None, max_length=500)
    line_items: list[InvoiceItemUpdate] | None = Field(default=None, max_length=500)

    @field_validator("currency")
    @classmethod
    def _normalize_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        code = value.strip().upper()
        if not _CURRENCY_PATTERN.fullmatch(code):
            raise ValueError("Currency must be a three-letter ISO 4217 code.")
        return code


def invoice_payload(invoice: Any, items: tuple[Any, ...]) -> dict[str, Any]:
    """Build a response payload from an ORM invoice and its ordered items."""
    return {
        "id": invoice.id,
        "organization_id": invoice.organization_id,
        "document_id": invoice.document_id,
        "document_type": invoice.document_type,
        "vendor_name": invoice.vendor_name,
        "vendor_address": invoice.vendor_address,
        "vendor_tax_id": invoice.vendor_tax_id,
        "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.invoice_date,
        "due_date": invoice.due_date,
        "purchase_order_number": invoice.purchase_order_number,
        "currency": invoice.currency,
        "subtotal": invoice.subtotal,
        "discount_total": invoice.discount_total,
        "tax_total": invoice.tax_total,
        "total": invoice.total,
        "payment_terms": invoice.payment_terms,
        "version": invoice.version,
        "created_at": invoice.created_at,
        "updated_at": invoice.updated_at,
        "line_items": [InvoiceItemResponse.model_validate(item) for item in items],
    }
