"""Invoice read and edit routes."""

from typing import cast

from fastapi import APIRouter, Request

from app.api.deps import DbSession, DocumentEdit, DocumentRead
from app.core.config import Settings
from app.core.context import get_request_id
from app.core.errors import AppError
from app.schemas.invoices import InvoiceResponse, InvoiceUpdate, invoice_payload
from app.services.invoices import InvoiceBundle, InvoiceService

router = APIRouter(tags=["invoices"])


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _response(bundle: InvoiceBundle) -> InvoiceResponse:
    return InvoiceResponse.model_validate(invoice_payload(bundle.invoice, bundle.items))


@router.get(
    "/documents/{document_id}/invoice",
    response_model=InvoiceResponse,
    summary="Get the normalized invoice",
)
async def get_invoice(
    request: Request,
    context: DocumentRead,
    session: DbSession,
) -> InvoiceResponse:
    bundle = await InvoiceService(session, _settings(request)).get(context.document.id)
    if bundle is None:
        raise AppError(
            "invoice_not_found",
            "No extracted invoice is available.",
            status_code=409,
        )
    return _response(bundle)


@router.patch(
    "/documents/{document_id}/invoice",
    response_model=InvoiceResponse,
    summary="Edit the normalized invoice with optimistic concurrency",
)
async def update_invoice(
    request: Request,
    context: DocumentEdit,
    session: DbSession,
    payload: InvoiceUpdate,
) -> InvoiceResponse:
    bundle = await InvoiceService(session, _settings(request)).update(
        context.document.id,
        actor=context.user,
        patch=payload,
        request_id=get_request_id(),
    )
    return _response(bundle)
