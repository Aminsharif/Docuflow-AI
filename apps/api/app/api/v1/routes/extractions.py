"""Extraction run history routes."""

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import DbSession, DocumentRead
from app.models import ExtractionRun
from app.schemas.extractions import ExtractionRunListResponse, ExtractionRunResponse

router = APIRouter(tags=["extractions"])


@router.get(
    "/documents/{document_id}/extractions",
    response_model=ExtractionRunListResponse,
    summary="List extraction runs for a document",
)
async def list_extractions(
    context: DocumentRead,
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ExtractionRunListResponse:
    runs = (
        await session.scalars(
            select(ExtractionRun)
            .where(ExtractionRun.document_id == context.document.id)
            .order_by(ExtractionRun.started_at.desc(), ExtractionRun.id.desc())
            .limit(limit)
        )
    ).all()
    return ExtractionRunListResponse(
        items=[ExtractionRunResponse.model_validate(run) for run in runs]
    )
