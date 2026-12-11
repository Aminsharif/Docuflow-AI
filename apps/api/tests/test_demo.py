"""Public demo session, isolation, quota and cleanup tests."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org, make_pdf
from tests.helpers import client_for, execute, post, request_with_csrf, scalar

from app.models import DemoSession, Document, OutboxEvent, WorkflowExecution
from app.services.demo import DemoService
from app.services.outbox import OutboxDispatcher

BASE = "/api/v1"

INTEGRATION_PAYLOAD = {
    "type": "n8n",
    "name": "Demo sandbox",
    "webhook_url": "https://n8n.example.com/webhook/demo",
    "signing_secret": "demo-signing-secret-value",
}

_TRUNCATE = (
    "TRUNCATE TABLE demo_sessions, rate_limit_counters, workflow_executions, "
    "outbox_events, audit_logs, validation_results, invoice_items, invoices, "
    "extraction_runs, field_changes, approvals, idempotency_keys, integrations, "
    "documents, jobs, invitations, organization_members, sessions, users, "
    "organizations RESTART IDENTITY CASCADE"
)


@pytest.fixture(autouse=True)
async def clean_tables(
    test_database_url: str,
    migrated_database: None,
) -> None:
    await _reset(test_database_url)
    yield
    await _reset(test_database_url)


async def _reset(database_url: str) -> None:
    engine = create_async_engine(database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(text(_TRUNCATE))
    finally:
        await engine.dispose()


def _app(storage_app_factory: object, **overrides: object) -> object:
    return storage_app_factory(demo_mode=True, **overrides)  # type: ignore[operator]


async def _start(client: object) -> dict[str, object]:
    response = await post(client, f"{BASE}/demo/sessions")  # type: ignore[arg-type]
    assert response.status_code == 201, response.text
    return response.json()


async def _documents(client: object, organization_id: object) -> dict[str, dict[str, object]]:
    response = await client.get(  # type: ignore[attr-defined]
        f"{BASE}/organizations/{organization_id}/documents"
    )
    assert response.status_code == 200, response.text
    return {item["filename"]: item for item in response.json()["items"]}


async def test_demo_is_disabled_by_default(
    storage_app_factory: object,
) -> None:
    app = storage_app_factory(demo_mode=False)  # type: ignore[operator]
    try:
        async with client_for(app) as client:
            response = await post(client, f"{BASE}/demo/sessions")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "demo_disabled"
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_demo_session_creates_isolated_fixtures(
    storage_app_factory: object,
) -> None:
    app = _app(storage_app_factory)
    try:
        async with client_for(app) as client:
            started = await _start(client)
            organization_id = started["organization_id"]
            assert started["sandbox_notice"]

            me = await client.get(f"{BASE}/users/me")
            session = await client.get(f"{BASE}/demo/session")
            organizations = await client.get(f"{BASE}/organizations")
            documents = await _documents(client, organization_id)
            approvals = await client.get(f"{BASE}/organizations/{organization_id}/approvals")

            clean = documents["demo-clean-invoice.pdf"]
            missing = documents["demo-missing-field-invoice.pdf"]
            arithmetic = documents["demo-arithmetic-invoice.pdf"]

            clean_validation = await client.get(f"{BASE}/documents/{clean['id']}/validation")
            missing_validation = await client.get(f"{BASE}/documents/{missing['id']}/validation")
            arithmetic_validation = await client.get(
                f"{BASE}/documents/{arithmetic['id']}/validation"
            )

        assert session.status_code == 200
        assert session.json()["organization_id"] == organization_id
        assert session.json()["quotas"]["limits"]["upload"] == 0
        assert me.status_code == 200
        assert me.json()["email"].endswith("@demo.example.com")
        assert organizations.status_code == 200
        assert organizations.json()["total"] == 1
        assert organizations.json()["items"][0]["is_demo"] is True
        assert len(documents) == 3
        assert clean["status"] == "pending_approval"
        assert missing["status"] == "review_required"
        assert arithmetic["status"] == "review_required"
        assert approvals.status_code == 200
        assert approvals.json()["total"] == 1
        assert approvals.json()["items"][0]["document_id"] == clean["id"]

        assert clean_validation.status_code == 200
        assert clean_validation.json()["error_count"] == 0
        assert missing_validation.json()["error_count"] >= 1
        assert arithmetic_validation.json()["error_count"] >= 1
        assert "required.invoice_number" in {
            item["rule_code"] for item in missing_validation.json()["findings"]
        }
        assert "totals.arithmetic_mismatch" in {
            item["rule_code"] for item in arithmetic_validation.json()["findings"]
        }
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_demo_blocks_uploads_org_creation_processing_and_integrations(
    storage_app_factory: object,
) -> None:
    app = _app(storage_app_factory)
    try:
        async with client_for(app) as client:
            started = await _start(client)
            organization_id = started["organization_id"]
            documents = await _documents(client, organization_id)
            missing_id = documents["demo-missing-field-invoice.pdf"]["id"]

            upload = await request_with_csrf(
                client,
                "POST",
                f"{BASE}/organizations/{organization_id}/documents",
                files={"file": ("new.pdf", make_pdf(1), "application/pdf")},
            )
            organization = await post(
                client,
                f"{BASE}/organizations",
                json={"name": "Escaped demo"},
            )
            integration = await post(
                client,
                f"{BASE}/organizations/{organization_id}/integrations",
                json=INTEGRATION_PAYLOAD,
            )
            process = await post(client, f"{BASE}/documents/{missing_id}/process")
            retry = await post(client, f"{BASE}/documents/{missing_id}/retry")
            delete = await request_with_csrf(
                client,
                "DELETE",
                f"{BASE}/documents/{missing_id}",
            )

        assert upload.status_code == 403
        assert upload.json()["error"]["code"] == "demo_upload_disabled"
        assert organization.status_code == 403
        assert organization.json()["error"]["code"] == "demo_organization_disabled"
        assert integration.status_code == 403
        assert integration.json()["error"]["code"] == "demo_integrations_disabled"
        assert process.status_code == 403
        assert process.json()["error"]["code"] == "demo_processing_disabled"
        assert retry.status_code == 403
        assert retry.json()["error"]["code"] == "demo_processing_disabled"
        assert delete.status_code == 403
        assert delete.json()["error"]["code"] == "demo_action_disabled"
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_demo_action_quotas(
    storage_app_factory: object,
) -> None:
    app = _app(
        storage_app_factory,
        demo_review_quota=1,
        demo_approval_quota=0,
    )
    try:
        async with client_for(app) as client:
            started = await _start(client)
            organization_id = started["organization_id"]
            documents = await _documents(client, organization_id)
            clean_id = documents["demo-clean-invoice.pdf"]["id"]
            missing_id = documents["demo-missing-field-invoice.pdf"]["id"]
            arithmetic_id = documents["demo-arithmetic-invoice.pdf"]["id"]

            first_submit = await post(
                client,
                f"{BASE}/documents/{missing_id}/submit-for-approval",
                json={"version": 1},
            )
            second_submit = await post(
                client,
                f"{BASE}/documents/{arithmetic_id}/submit-for-approval",
                json={"version": 1},
            )
            approve = await post(
                client,
                f"{BASE}/documents/{clean_id}/approve",
                json={"version": 2},
            )

        assert first_submit.status_code == 200
        assert second_submit.status_code == 429
        assert second_submit.json()["error"]["code"] == "demo_quota_exceeded"
        assert second_submit.json()["error"]["details"]["action"] == "review"
        assert approve.status_code == 429
        assert approve.json()["error"]["code"] == "demo_quota_exceeded"
        assert approve.json()["error"]["details"]["action"] == "approval"
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_demo_session_creation_is_rate_limited(
    storage_app_factory: object,
) -> None:
    app = _app(
        storage_app_factory,
        rate_limit_enabled=True,
        demo_session_rate_limit_attempts=1,
    )
    try:
        async with client_for(app) as client:
            first = await post(client, f"{BASE}/demo/sessions")
            second = await post(client, f"{BASE}/demo/sessions")

        assert first.status_code == 201
        assert second.status_code == 429
        assert second.json()["error"]["code"] == "rate_limited"
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_demo_is_isolated_from_a_real_tenant(
    storage_app_factory: object,
) -> None:
    app = _app(storage_app_factory)
    try:
        async with client_for(app) as real, client_for(app) as demo:
            real_organization = await create_org(
                real,
                email="real-tenant@example.com",
                name="Real tenant",
            )
            started = await _start(demo)
            demo_organization = started["organization_id"]

            real_organizations = await real.get(f"{BASE}/organizations")
            demo_organizations = await demo.get(f"{BASE}/organizations")
            real_to_demo = await real.get(f"{BASE}/organizations/{demo_organization}")
            demo_to_real = await demo.get(f"{BASE}/organizations/{real_organization}")

        assert real_organizations.json()["total"] == 1
        assert real_organizations.json()["items"][0]["is_demo"] is False
        assert demo_organizations.json()["total"] == 1
        assert demo_organizations.json()["items"][0]["is_demo"] is True
        assert real_to_demo.status_code == 404
        assert demo_to_real.status_code == 404
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_demo_expiry_and_cleanup_remove_records_and_objects(
    storage_app_factory: object,
    test_database_url: str,
) -> None:
    app = _app(storage_app_factory)
    try:
        async with client_for(app) as client:
            started = await _start(client)
            organization_id = started["organization_id"]
            user_id = started["user_id"]
            demo_id = started["id"]

            async with app.state.session_factory() as session:
                keys = (
                    await session.scalars(
                        select(Document.storage_key).where(
                            Document.organization_id == uuid.UUID(organization_id)
                        )
                    )
                ).all()
                demo = await session.get(DemoSession, uuid.UUID(demo_id))
                assert demo is not None
                demo.expires_at = datetime.now(UTC) - timedelta(minutes=1)
                await session.commit()

            await execute(
                test_database_url,
                "update sessions set expires_at = now() - interval '1 minute' "
                "where id = (select session_id from demo_sessions where id = :id)",
                id=uuid.UUID(demo_id),
            )
            expired = await client.get(f"{BASE}/users/me")
            assert expired.status_code == 401

            async with app.state.session_factory() as session:
                cleaned = await DemoService(
                    session,
                    app.state.settings,
                    app.state.storage,
                ).cleanup_expired()
            assert cleaned == 1

        assert (
            await scalar(
                test_database_url,
                "select count(*) from demo_sessions where id = :id",
                id=uuid.UUID(demo_id),
            )
            == 0
        )
        assert (
            await scalar(
                test_database_url,
                "select count(*) from organizations where id = :id",
                id=uuid.UUID(organization_id),
            )
            == 0
        )
        assert (
            await scalar(
                test_database_url,
                "select count(*) from users where id = :id",
                id=uuid.UUID(user_id),
            )
            == 0
        )
        assert (
            await scalar(
                test_database_url,
                "select count(*) from documents where organization_id = :id",
                id=uuid.UUID(organization_id),
            )
            == 0
        )
        for key in keys:
            assert await app.state.storage.exists(key) is False
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()


async def test_demo_approval_simulates_automation_without_http(
    storage_app_factory: object,
) -> None:
    app = _app(storage_app_factory)
    try:
        async with client_for(app) as client:
            started = await _start(client)
            organization_id = started["organization_id"]
            documents = await _documents(client, organization_id)
            clean_id = documents["demo-clean-invoice.pdf"]["id"]

            approved = await post(
                client,
                f"{BASE}/documents/{clean_id}/approve",
                json={"version": 2},
            )
            assert approved.status_code == 200
            assert approved.json()["status"] == "approved"

            calls: list[httpx.Request] = []

            def handler(request: httpx.Request) -> httpx.Response:
                calls.append(request)
                return httpx.Response(200, json={"ok": True})

            dispatcher = OutboxDispatcher(
                app.state.session_factory,
                app.state.settings,
                transport=httpx.MockTransport(handler),
            )
            assert await dispatcher.run_once() is True

        assert calls == []
        async with app.state.session_factory() as session:
            execution = await session.scalar(
                select(WorkflowExecution).where(
                    WorkflowExecution.organization_id == uuid.UUID(organization_id)
                )
            )
            event = await session.scalar(
                select(OutboxEvent).where(OutboxEvent.organization_id == uuid.UUID(organization_id))
            )
        assert execution is not None
        assert execution.status == "succeeded"
        assert execution.response_summary["sandbox"] is True
        assert event is not None
        assert event.status == "dispatched"
    finally:
        engine = getattr(app.state, "engine", None)
        if engine is not None:
            await engine.dispose()
