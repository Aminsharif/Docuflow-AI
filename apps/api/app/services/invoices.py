"""Invoice reads and optimistic-concurrency edits with field history."""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.domain.documents import DocumentStatus
from app.models import AuditLog, Document, FieldChange, Invoice, InvoiceItem, User
from app.schemas.invoices import InvoiceItemUpdate, InvoiceUpdate
from app.services.validation import ValidationService
from app.validation import format_decimal

_ITEM_FIELDS = ("description", "quantity", "unit_price", "tax_rate", "line_total")
_EDITABLE_SCALARS = (
    "document_type",
    "vendor_name",
    "vendor_address",
    "vendor_tax_id",
    "invoice_number",
    "invoice_date",
    "due_date",
    "purchase_order_number",
    "currency",
    "subtotal",
    "discount_total",
    "tax_total",
    "total",
    "payment_terms",
)


@dataclass(frozen=True)
class InvoiceBundle:
    invoice: Invoice
    items: tuple[InvoiceItem, ...]


class InvoiceService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._db = session
        self._settings = settings
        self._validation = ValidationService(session, settings)

    async def get(self, document_id: uuid.UUID) -> InvoiceBundle | None:
        invoice = await self._db.scalar(select(Invoice).where(Invoice.document_id == document_id))
        if invoice is None:
            return None
        return InvoiceBundle(invoice=invoice, items=await self._items(invoice.id))

    async def update(
        self,
        document_id: uuid.UUID,
        *,
        actor: User,
        patch: InvoiceUpdate,
        request_id: str | None = None,
    ) -> InvoiceBundle:
        document = await self._db.scalar(
            select(Document)
            .where(Document.id == document_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if document is None:
            raise AppError("not_found", "Document not found.", status_code=404)

        invoice = await self._db.scalar(
            select(Invoice)
            .where(Invoice.document_id == document_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if invoice is None:
            raise AppError(
                "invoice_not_found",
                "No extracted invoice is available for editing.",
                status_code=409,
            )

        if document.status != DocumentStatus.REVIEW_REQUIRED.value:
            raise AppError(
                "invalid_state",
                "The invoice can only be edited while the document is in review.",
                status_code=409,
                details={"document_status": document.status},
            )

        if invoice.version != patch.version:
            raise AppError(
                "version_conflict",
                "The invoice was changed by someone else. Reload and try again.",
                status_code=409,
                details={
                    "current_version": invoice.version,
                    "provided_version": patch.version,
                },
            )

        items = await self._items(invoice.id)
        changes: list[FieldChange] = []
        provided = patch.model_fields_set
        reason = patch.reason

        for field_name in _EDITABLE_SCALARS:
            if field_name not in provided:
                continue
            old_value = getattr(invoice, field_name)
            new_value = getattr(patch, field_name)
            if old_value == new_value:
                continue
            changes.append(
                self._change(
                    document_id,
                    actor,
                    reason,
                    field_name,
                    _json_value(old_value),
                    _json_value(new_value),
                )
            )
            setattr(invoice, field_name, new_value)

        if "line_items" in provided and patch.line_items is not None:
            item_changes = self._replace_items(
                invoice,
                items,
                patch.line_items,
                document_id=document_id,
                actor=actor,
                reason=reason,
            )
            if item_changes:
                await self._db.execute(
                    delete(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id)
                )
                for position, item in enumerate(patch.line_items, start=1):
                    self._db.add(
                        InvoiceItem(
                            invoice_id=invoice.id,
                            position=position,
                            description=item.description,
                            quantity=item.quantity,
                            unit_price=item.unit_price,
                            tax_rate=item.tax_rate,
                            line_total=item.line_total,
                        )
                    )
                changes.extend(item_changes)

        if not changes:
            await self._db.commit()
            return InvoiceBundle(invoice=invoice, items=items)

        invoice.version += 1
        self._db.add_all(changes)
        self._db.add(
            AuditLog(
                organization_id=invoice.organization_id,
                actor_type="user",
                actor_id=actor.id,
                action="document.edited",
                resource_type="document",
                resource_id=document_id,
                metadata_json={
                    "fields": sorted({change.field_path for change in changes}),
                    "reason": reason,
                },
                request_id=request_id,
            )
        )
        try:
            await self._db.flush()
            await self._validation.store_for_invoice(invoice, commit=False)
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise

        refreshed = await self.get(document_id)
        if refreshed is None:
            raise AppError(
                "invoice_not_found",
                "No extracted invoice is available for editing.",
                status_code=409,
            )
        return refreshed

    async def _items(self, invoice_id: uuid.UUID) -> tuple[InvoiceItem, ...]:
        return tuple(
            (
                await self._db.scalars(
                    select(InvoiceItem)
                    .where(InvoiceItem.invoice_id == invoice_id)
                    .order_by(InvoiceItem.position)
                )
            ).all()
        )

    def _replace_items(
        self,
        invoice: Invoice,
        old_items: tuple[InvoiceItem, ...],
        new_items: list[InvoiceItemUpdate],
        *,
        document_id: uuid.UUID,
        actor: User,
        reason: str | None,
    ) -> list[FieldChange]:
        old_by_position = {item.position: item for item in old_items}
        new_by_position = {position: item for position, item in enumerate(new_items, start=1)}
        changes: list[FieldChange] = []
        for position in range(1, max(len(old_items), len(new_items)) + 1):
            old_item = old_by_position.get(position)
            new_item = new_by_position.get(position)
            if old_item is not None and new_item is not None:
                for field_name in _ITEM_FIELDS:
                    old_value = getattr(old_item, field_name)
                    new_value = getattr(new_item, field_name)
                    if old_value == new_value:
                        continue
                    changes.append(
                        self._change(
                            document_id,
                            actor,
                            reason,
                            f"line_items[{position}].{field_name}",
                            _json_value(old_value),
                            _json_value(new_value),
                        )
                    )
            elif new_item is not None:
                changes.append(
                    self._change(
                        document_id,
                        actor,
                        reason,
                        f"line_items[{position}]",
                        None,
                        _item_values(new_item),
                    )
                )
            elif old_item is not None:
                changes.append(
                    self._change(
                        document_id,
                        actor,
                        reason,
                        f"line_items[{position}]",
                        _item_values(old_item),
                        None,
                    )
                )
        return changes

    def _change(
        self,
        document_id: uuid.UUID,
        actor: User,
        reason: str | None,
        field_path: str,
        old_value: Any,
        new_value: Any,
    ) -> FieldChange:
        return FieldChange(
            document_id=document_id,
            field_path=field_path,
            old_value_json=old_value,
            new_value_json=new_value,
            actor_user_id=actor.id,
            reason=reason,
        )


def _json_value(value: object | None) -> Any:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return format_decimal(value)
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, (str, int, float, bool)):
        return str(value)
    return value


def _item_values(item: InvoiceItem | InvoiceItemUpdate) -> dict[str, Any]:
    return {field_name: _json_value(getattr(item, field_name)) for field_name in _ITEM_FIELDS}
