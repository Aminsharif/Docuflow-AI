"""Short-lived, isolated public demo workspaces."""

import hashlib
import logging
import secrets
import time
import uuid
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pymupdf
from anyio import to_thread
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import generate_session_token, hash_password, hash_token
from app.domain.documents import DocumentStatus
from app.models import (
    DemoSession,
    Document,
    ExtractionRun,
    Invoice,
    InvoiceItem,
    Organization,
    OrganizationMember,
    User,
    UserSession,
)
from app.services.validation import ValidationService
from app.storage.base import ObjectStorage
from app.storage.keys import build_object_key

logger = logging.getLogger(__name__)

DEMO_EMAIL_DOMAIN = "demo.example.com"
DEMO_ORG_FLAG = "demo"
DEMO_ACTION_UPLOAD = "upload"
DEMO_ACTION_REVALIDATE = "revalidate"
DEMO_ACTION_REVIEW = "review"
DEMO_ACTION_APPROVAL = "approval"
DEMO_STATUS_ACTIVE = "active"
DEMO_STATUS_EXPIRED = "expired"


@dataclass(frozen=True)
class DemoFixture:
    filename: str
    lines: tuple[str, ...]
    vendor_name: str
    invoice_number: str | None
    invoice_date: date
    due_date: date
    currency: str
    subtotal: Decimal
    tax_total: Decimal
    total: Decimal
    item_description: str
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal
    status: DocumentStatus
    version: int


_FIXTURES: tuple[DemoFixture, ...] = (
    DemoFixture(
        filename="demo-clean-invoice.pdf",
        lines=(
            "DEMO SUPPLIES LTD",
            "Invoice DEMO-1001",
            "Invoice date: 2026-12-01",
            "Due date: 2026-12-31",
            "2 x Demo widget @ 50.00 = 100.00",
            "Subtotal: 100.00",
            "Tax: 5.00",
            "Total: 105.00",
            "Fictional sample - no real customer data",
        ),
        vendor_name="Demo Supplies Ltd",
        invoice_number="DEMO-1001",
        invoice_date=date(2026, 12, 1),
        due_date=date(2026, 12, 31),
        currency="USD",
        subtotal=Decimal("100.00"),
        tax_total=Decimal("5.00"),
        total=Decimal("105.00"),
        item_description="Demo widget",
        quantity=Decimal("2"),
        unit_price=Decimal("50.00"),
        line_total=Decimal("100.00"),
        status=DocumentStatus.PENDING_APPROVAL,
        version=2,
    ),
    DemoFixture(
        filename="demo-missing-field-invoice.pdf",
        lines=(
            "DEMO COMPONENTS INC",
            "Invoice number: missing on purpose",
            "Invoice date: 2026-12-02",
            "Due date: 2026-12-31",
            "1 x Demo component @ 200.00 = 200.00",
            "Subtotal: 200.00",
            "Tax: 10.00",
            "Total: 210.00",
            "Fictional sample - no real customer data",
        ),
        vendor_name="Demo Components Inc",
        invoice_number=None,
        invoice_date=date(2026, 12, 2),
        due_date=date(2026, 12, 31),
        currency="USD",
        subtotal=Decimal("200.00"),
        tax_total=Decimal("10.00"),
        total=Decimal("210.00"),
        item_description="Demo component",
        quantity=Decimal("1"),
        unit_price=Decimal("200.00"),
        line_total=Decimal("200.00"),
        status=DocumentStatus.REVIEW_REQUIRED,
        version=1,
    ),
    DemoFixture(
        filename="demo-arithmetic-invoice.pdf",
        lines=(
            "DEMO OFFICE CO",
            "Invoice DEMO-1003",
            "Invoice date: 2026-12-03",
            "Due date: 2026-12-31",
            "3 x Demo office item @ 100.00 = 300.00",
            "Subtotal: 300.00",
            "Tax: 15.00",
            "Total shown: 999.00 (intentional mismatch)",
            "Fictional sample - no real customer data",
        ),
        vendor_name="Demo Office Co",
        invoice_number="DEMO-1003",
        invoice_date=date(2026, 12, 3),
        due_date=date(2026, 12, 31),
        currency="USD",
        subtotal=Decimal("300.00"),
        tax_total=Decimal("15.00"),
        total=Decimal("999.00"),
        item_description="Demo office item",
        quantity=Decimal("3"),
        unit_price=Decimal("100.00"),
        line_total=Decimal("300.00"),
        status=DocumentStatus.REVIEW_REQUIRED,
        version=1,
    ),
)


@dataclass(frozen=True)
class DemoSessionInfo:
    session: DemoSession
    organization: Organization
    user: User
    remaining_seconds: int
    limits: dict[str, int]
    usage: dict[str, int]


def is_demo_organization(organization: Organization) -> bool:
    return bool(organization.settings_json.get(DEMO_ORG_FLAG))


def _quota_payload(settings: Settings) -> dict[str, object]:
    limits = {
        DEMO_ACTION_UPLOAD: 0,
        DEMO_ACTION_REVALIDATE: settings.demo_revalidate_quota,
        DEMO_ACTION_REVIEW: settings.demo_review_quota,
        DEMO_ACTION_APPROVAL: settings.demo_approval_quota,
    }
    return {
        "limits": limits,
        "usage": {action: 0 for action in limits},
    }


def _render_pdf(lines: tuple[str, ...]) -> bytes:
    document = pymupdf.open()  # type: ignore[no-untyped-call]
    try:
        page = document.new_page()
        y = 72.0
        for line in lines:
            page.insert_text((72, y), line, fontsize=11)
            y += 18
        return bytes(document.tobytes())  # type: ignore[no-untyped-call]
    finally:
        document.close()  # type: ignore[no-untyped-call]


class DemoService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        storage: ObjectStorage | None = None,
    ) -> None:
        self._db = session
        self._settings = settings
        self._storage = storage

    async def start(
        self,
        *,
        user_agent: str | None,
        ip_hash: str | None,
    ) -> tuple[str, DemoSessionInfo]:
        if not self._settings.demo_mode:
            raise AppError(
                "demo_disabled",
                "The public demo is not enabled.",
                status_code=404,
            )
        if self._storage is None:
            raise RuntimeError("Demo sessions require object storage.")

        now = datetime.now(UTC)
        expires_at = now + timedelta(minutes=self._settings.demo_session_ttl_minutes)
        token = generate_session_token()
        token_hash = hash_token(token)

        user = User(
            email=f"demo+{uuid.uuid4().hex}@{DEMO_EMAIL_DOMAIN}",
            password_hash=hash_password(secrets.token_urlsafe(32)),
            display_name="Demo visitor",
        )
        organization = Organization(
            name="DocuFlow Demo",
            slug=f"demo-{uuid.uuid4().hex[:12]}",
            default_currency="USD",
            settings_json={DEMO_ORG_FLAG: True},
        )
        self._db.add_all([user, organization])
        await self._db.flush()

        self._db.add(
            OrganizationMember(
                organization_id=organization.id,
                user_id=user.id,
                role="owner",
                joined_at=now,
            )
        )
        session_row = UserSession(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=expires_at,
            user_agent=user_agent,
            ip_hash=ip_hash,
        )
        self._db.add(session_row)
        await self._db.flush()

        demo = DemoSession(
            user_id=user.id,
            organization_id=organization.id,
            session_id=session_row.id,
            token_hash=token_hash,
            status=DEMO_STATUS_ACTIVE,
            quota_json=_quota_payload(self._settings),
            expires_at=expires_at,
        )
        self._db.add(demo)
        await self._db.flush()

        storage_keys: list[str] = []
        try:
            await self._seed_fixtures(user, organization, storage_keys)
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            if self._storage is not None:
                for key in storage_keys:
                    with suppress(Exception):
                        await self._storage.delete(key)
            raise

        await self._db.refresh(demo)
        await self._db.refresh(organization)
        await self._db.refresh(user)
        logger.info(
            "demo_session_started",
            extra={
                "demo_session_id": str(demo.id),
                "fixture_count": len(_FIXTURES),
            },
        )
        return token, _info(demo, organization, user)

    async def _seed_fixtures(
        self,
        user: User,
        organization: Organization,
        storage_keys: list[str],
    ) -> None:
        if self._storage is None:
            raise RuntimeError("Demo sessions require object storage.")

        now = datetime.now(UTC)
        for fixture in _FIXTURES:
            data = await to_thread.run_sync(_render_pdf, fixture.lines)
            storage_key = build_object_key("pdf")
            await self._storage.put(
                storage_key,
                data,
                content_type="application/pdf",
            )
            storage_keys.append(storage_key)

            document = Document(
                organization_id=organization.id,
                uploaded_by=user.id,
                storage_key=storage_key,
                filename=fixture.filename,
                mime_type="application/pdf",
                size_bytes=len(data),
                checksum=hashlib.sha256(data).hexdigest(),
                page_count=1,
                status=fixture.status.value,
                version=fixture.version,
            )
            self._db.add(document)
            await self._db.flush()

            run = ExtractionRun(
                document_id=document.id,
                provider="demo-fixture",
                model="prepared",
                schema_version="1.0",
                status="succeeded",
                page_count=1,
                started_at=now,
                completed_at=now,
            )
            self._db.add(run)
            await self._db.flush()

            invoice = Invoice(
                organization_id=organization.id,
                document_id=document.id,
                extraction_run_id=run.id,
                document_type="invoice",
                vendor_name=fixture.vendor_name,
                invoice_number=fixture.invoice_number,
                invoice_date=fixture.invoice_date,
                due_date=fixture.due_date,
                currency=fixture.currency,
                subtotal=fixture.subtotal,
                tax_total=fixture.tax_total,
                total=fixture.total,
                payment_terms="Net 30",
                version=1,
            )
            self._db.add(invoice)
            await self._db.flush()

            self._db.add(
                InvoiceItem(
                    invoice_id=invoice.id,
                    position=1,
                    description=fixture.item_description,
                    quantity=fixture.quantity,
                    unit_price=fixture.unit_price,
                    line_total=fixture.line_total,
                )
            )
            await self._db.flush()
            await ValidationService(self._db, self._settings).store_for_invoice(
                invoice,
                commit=False,
            )

    async def get_for_session(self, session_id: uuid.UUID) -> DemoSessionInfo | None:
        row = await self._db.scalar(select(DemoSession).where(DemoSession.session_id == session_id))
        if row is None:
            return None
        organization = await self._db.get(Organization, row.organization_id)
        user = await self._db.get(User, row.user_id)
        if organization is None or user is None:
            return None
        return _info(row, organization, user)

    async def require_active(self, session_id: uuid.UUID) -> DemoSessionInfo:
        info = await self.get_for_session(session_id)
        if info is None:
            raise AppError(
                "demo_not_active",
                "No active demo session was found.",
                status_code=404,
            )
        if info.session.status != DEMO_STATUS_ACTIVE or info.remaining_seconds <= 0:
            raise AppError(
                "demo_expired",
                "This demo session has expired.",
                status_code=403,
            )
        return info

    async def assert_not_demo(
        self,
        session_id: uuid.UUID,
        *,
        code: str,
        message: str,
    ) -> None:
        row = await self._db.scalar(select(DemoSession).where(DemoSession.session_id == session_id))
        if row is None:
            return
        if row.status != DEMO_STATUS_ACTIVE or row.expires_at <= datetime.now(UTC):
            raise AppError(
                "demo_expired",
                "This demo session has expired.",
                status_code=403,
            )
        raise AppError(code, message, status_code=403)

    async def assert_upload_allowed(
        self,
        session_id: uuid.UUID,
        organization: Organization,
    ) -> None:
        demo_row = await self._db.scalar(
            select(DemoSession.id).where(DemoSession.session_id == session_id)
        )
        if is_demo_organization(organization) or demo_row is not None:
            raise AppError(
                "demo_upload_disabled",
                "Uploads are disabled in the public demo.",
                status_code=403,
            )

    async def consume(self, session_id: uuid.UUID, action: str) -> None:
        row = await self._get_locked(session_id)
        if row is None:
            return
        await self._consume(row, action)

    async def cleanup_expired(self, now: datetime | None = None) -> int:
        current = now or datetime.now(UTC)
        rows = (
            await self._db.scalars(
                select(DemoSession)
                .where(DemoSession.expires_at <= current)
                .with_for_update(skip_locked=True)
            )
        ).all()

        cleaned = 0
        storage_keys: list[str] = []
        for row in rows:
            organization = await self._db.get(Organization, row.organization_id)
            user = await self._db.get(User, row.user_id)
            if organization is None or not is_demo_organization(organization):
                row.status = DEMO_STATUS_EXPIRED
                continue

            document_keys = (
                await self._db.scalars(
                    select(Document.storage_key).where(Document.organization_id == organization.id)
                )
            ).all()
            storage_keys.extend(document_keys)

            await self._db.execute(delete(Organization).where(Organization.id == organization.id))
            if (
                user is not None
                and user.email.startswith("demo+")
                and user.email.endswith(f"@{DEMO_EMAIL_DOMAIN}")
            ):
                await self._db.execute(delete(User).where(User.id == user.id))
            cleaned += 1

        await self._db.commit()
        if self._storage is not None:
            for key in storage_keys:
                try:
                    await self._storage.delete(key)
                except Exception:
                    logger.warning(
                        "demo_object_delete_failed",
                        extra={"storage_key": key},
                    )
        if cleaned:
            logger.info("demo_sessions_cleaned", extra={"demo_session_count": cleaned})
        return cleaned

    async def _get_locked(self, session_id: uuid.UUID) -> DemoSession | None:
        return await self._db.scalar(
            select(DemoSession).where(DemoSession.session_id == session_id).with_for_update()
        )

    async def _consume(
        self,
        row: DemoSession,
        action: str,
    ) -> None:
        if row.status != DEMO_STATUS_ACTIVE or row.expires_at <= datetime.now(UTC):
            raise AppError(
                "demo_expired",
                "This demo session has expired.",
                status_code=403,
            )

        quota = dict(row.quota_json or {})
        limits = dict(quota.get("limits", {}))
        usage = dict(quota.get("usage", {}))
        limit = int(limits.get(action, 0))
        used = int(usage.get(action, 0))
        if used >= limit:
            raise AppError(
                "demo_quota_exceeded",
                "The demo action quota has been reached.",
                status_code=429,
                details={
                    "action": action,
                    "limit": limit,
                    "used": used,
                },
            )

        usage[action] = used + 1
        quota["usage"] = usage
        row.quota_json = quota
        await self._db.commit()


class DemoCleanup:
    """Periodic cleanup adapter used by the worker loop."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        storage: ObjectStorage,
        *,
        interval_seconds: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._storage = storage
        self._interval = interval_seconds or settings.demo_cleanup_interval_seconds
        self._clock = clock
        self._next_run = 0.0

    async def run_once(self) -> bool:
        current = self._clock()
        if current < self._next_run:
            return False
        self._next_run = current + self._interval
        async with self._session_factory() as session:
            cleaned = await DemoService(
                session,
                self._settings,
                self._storage,
            ).cleanup_expired()
        return cleaned > 0


def _info(
    row: DemoSession,
    organization: Organization,
    user: User,
) -> DemoSessionInfo:
    now = datetime.now(UTC)
    remaining = max(0, int((row.expires_at - now).total_seconds()))
    quota = dict(row.quota_json or {})
    limits = {str(k): int(v) for k, v in dict(quota.get("limits", {})).items()}
    usage = {str(k): int(v) for k, v in dict(quota.get("usage", {})).items()}
    return DemoSessionInfo(
        session=row,
        organization=organization,
        user=user,
        remaining_seconds=remaining,
        limits=limits,
        usage=usage,
    )
