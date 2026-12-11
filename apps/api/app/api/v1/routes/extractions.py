"""Extraction run history routes."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import DbSession, DocumentRead
from app.core.errors import AppError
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
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExtractionRunListResponse:
    conditions = (ExtractionRun.document_id == context.document.id,)
    total = int(
        await session.scalar(select(func.count()).select_from(ExtractionRun).where(*conditions))
        or 0
    )
    runs = (
        await session.scalars(
            select(ExtractionRun)
            .where(*conditions)
            .order_by(ExtractionRun.started_at.desc(), ExtractionRun.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return ExtractionRunListResponse(
        items=[ExtractionRunResponse.model_validate(run) for run in runs],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/documents/{document_id}/extractions/{run_id}",
    response_model=ExtractionRunResponse,
    summary="Get one extraction run",
)
async def get_extraction(
    context: DocumentRead,
    session: DbSession,
    run_id: uuid.UUID,
) -> ExtractionRunResponse:
    run = await session.scalar(
        select(ExtractionRun).where(
            ExtractionRun.id == run_id,
            ExtractionRun.document_id == context.document.id,
        )
    )
    if run is None:
        raise AppError("not_found", "Extraction run not found.", status_code=404)
    return ExtractionRunResponse.model_validate(run)
