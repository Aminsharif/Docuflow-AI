"""Validation read and revalidate routes."""

from typing import cast

from fastapi import APIRouter, Request

from app.api.deps import CurrentAuth, DbSession, DocumentProcess, DocumentRead
from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.validation import ValidationFindingResponse, ValidationResponse
from app.services.demo import DemoService
from app.services.rate_limit import RateLimiter
from app.services.validation import ValidationBundle, ValidationService

router = APIRouter(tags=["validation"])


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _response(bundle: ValidationBundle) -> ValidationResponse:
    invoice = bundle.invoice
    if invoice is None:
        raise AppError(
            "invoice_not_found",
            "No extracted invoice is available for validation.",
            status_code=409,
        )

    findings = [
        ValidationFindingResponse(
            rule_code=result.rule_code,
            severity=result.severity,
            message=result.message,
            field_path=result.field_path,
            expected=result.expected,
            actual=result.actual,
            rule_version=result.rule_version,
            details=result.details_json,
        )
        for result in bundle.results
    ]
    return ValidationResponse(
        document_id=invoice.document_id,
        invoice_id=invoice.id,
        invoice_version=invoice.version,
        findings=findings,
        error_count=sum(1 for item in findings if item.severity == "error"),
        warning_count=sum(1 for item in findings if item.severity == "warning"),
        info_count=sum(1 for item in findings if item.severity == "info"),
        has_errors=any(item.severity == "error" for item in findings),
    )


@router.get(
    "/documents/{document_id}/validation",
    response_model=ValidationResponse,
    summary="Get the stored validation findings",
)
async def get_validation(
    request: Request,
    context: DocumentRead,
    session: DbSession,
) -> ValidationResponse:
    bundle = await ValidationService(session, _settings(request)).load(context.document.id)
    return _response(bundle)


@router.post(
    "/documents/{document_id}/revalidate",
    response_model=ValidationResponse,
    summary="Run deterministic validation again",
)
async def revalidate(
    request: Request,
    context: DocumentProcess,
    auth: CurrentAuth,
    session: DbSession,
) -> ValidationResponse:
    settings = _settings(request)
    await DemoService(session, settings).consume(auth.session.id, "revalidate")
    await RateLimiter(session, settings).check(
        "document.revalidate",
        f"{context.organization.id}:{context.user.id}",
        limit=settings.validation_rate_limit_attempts,
        window_seconds=settings.validation_rate_limit_window_seconds,
    )
    bundle = await ValidationService(session, settings).validate_document(context.document.id)
    return _response(bundle)
