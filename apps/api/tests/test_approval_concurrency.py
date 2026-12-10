"""Concurrent approval transaction tests."""

import asyncio
import uuid

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.errors import AppError
from app.models import (
    Approval,
    AuditLog,
    Document,
    Invoice,
    Organization,
    OutboxEvent,
    User,
)
from app.schemas.documents import DocumentResponse
from app.services.reviews import DocumentReviewService


@pytest.fixture(autouse=True)
async def clean_tables(
    test_database_url: str,
    migrated_database: None,
) -> None:
    yield
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "TRUNCATE TABLE documents, jobs, invitations, organization_members, "
                    "sessions, users, organizations RESTART IDENTITY CASCADE"
                )
            )
    finally:
        await engine.dispose()


@pytest.fixture
async def session_factory(
    test_database_url: str,
    migrated_database: None,
) -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        yield factory
    finally:
        await engine.dispose()


async def test_two_approvers_produce_one_decision(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = User(
            email="concurrent@example.com",
            password_hash="not-a-real-hash",
            display_name="Approver",
        )
        organization = Organization(
            name="Concurrent Org",
            slug=f"concurrent-{uuid.uuid4().hex[:8]}",
        )
        session.add_all([user, organization])
        await session.flush()

        document = Document(
            organization_id=organization.id,
            uploaded_by=user.id,
            storage_key=uuid.uuid4().hex,
            filename="invoice.pdf",
            mime_type="application/pdf",
            size_bytes=100,
            checksum="f" * 64,
            page_count=1,
            status="pending_approval",
            version=1,
        )
        session.add(document)
        await session.flush()
        session.add(
            Invoice(
                organization_id=organization.id,
                document_id=document.id,
                document_type="invoice",
                vendor_name="Demo Supplies Ltd",
                invoice_number="DEMO-2026-001",
                currency="USD",
                subtotal=100,
                tax_total=5,
                total=105,
                version=1,
            )
        )
        await session.commit()
        document_id = document.id
        organization_id = organization.id
        user_id = user.id

    async def attempt() -> DocumentResponse:
        async with session_factory() as session:
            actor = await session.get(User, user_id)
            assert actor is not None
            return await DocumentReviewService(session).approve(
                document_id,
                actor=actor,
                organization_id=organization_id,
                actor_role="approver",
                expected_version=1,
            )

    results = await asyncio.gather(attempt(), attempt(), return_exceptions=True)
    successes = [result for result in results if isinstance(result, DocumentResponse)]
    failures = [result for result in results if isinstance(result, AppError)]

    assert len(successes) == 1
    assert successes[0].status == "approved"
    assert len(failures) == 1
    assert failures[0].status_code == 409

    async with session_factory() as session:
        document = await session.get(Document, document_id)
        assert document is not None
        assert document.status == "approved"
        assert document.version == 2
        assert (
            await session.scalar(
                select(func.count())
                .select_from(Approval)
                .where(Approval.document_id == document_id)
            )
            == 1
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.resource_id == document_id)
            )
            == 1
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(OutboxEvent.aggregate_id == document_id)
            )
            == 1
        )
