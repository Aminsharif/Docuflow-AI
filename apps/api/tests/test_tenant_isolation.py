"""Cross-tenant and object-level authorization matrix.

Every test here uses a second, fully authenticated tenant that owns its own
organization, documents, invoice, integration and execution. The second tenant
then tries to reach the first tenant's resources, including mixed paths where
the caller uses their own organization id with a foreign resource id.
"""

import base64
import hashlib
import hmac
import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org, make_pdf, upload_invoice
from tests.helpers import client_for, execute, post, register, request_with_csrf, scalar

BASE = "/api/v1"
INTEGRATION_KEY = base64.urlsafe_b64encode(b"t" * 32).decode("ascii")
INTEGRATION_PAYLOAD = {
    "type": "n8n",
    "name": "Tenant A sandbox",
    "webhook_url": "https://n8n.example.com/webhook/tenant-a",
    "signing_secret": "tenant-a-signing-secret",
}
INTEGRATION_PAYLOAD_B = {
    **INTEGRATION_PAYLOAD,
    "name": "Tenant B sandbox",
    "webhook_url": "https://n8n.example.com/webhook/tenant-b",
    "signing_secret": "tenant-b-signing-secret",
}

_TRUNCATE = (
    "TRUNCATE TABLE rate_limit_counters, workflow_executions, outbox_events, "
    "audit_logs, validation_results, invoice_items, invoices, extraction_runs, "
    "field_changes, approvals, idempotency_keys, integrations, documents, jobs, "
    "invitations, organization_members, sessions, users, organizations "
    "RESTART IDENTITY CASCADE"
)


@dataclass(frozen=True)
class RouteCase:
    method: str
    path: str
    expected: int = 404
    json: dict[str, Any] | None = None
    upload: bool = False


@dataclass
class TenantState:
    app: FastAPI
    owner_a: AsyncClient
    owner_b: AsyncClient
    org_a: str
    org_b: str
    user_a: str
    user_b: str
    document_a: str
    document_b: str
    integration_a: str
    integration_b: str
    execution_a: str
    execution_b: str
    event_a: str
    event_b: str


async def _reset_database(database_url: str) -> None:
    engine = create_async_engine(database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(text(_TRUNCATE))
    finally:
        await engine.dispose()


@pytest.fixture(autouse=True)
async def clean_tables(
    test_database_url: str,
    migrated_database: None,
) -> AsyncIterator[None]:
    await _reset_database(test_database_url)
    yield
    await _reset_database(test_database_url)


async def _seed_invoice(
    database_url: str,
    document_id: str,
    *,
    vendor: str,
    number: str,
    total: str,
) -> None:
    await execute(
        database_url,
        """
        insert into invoices (
            id, organization_id, document_id, document_type, vendor_name,
            invoice_number, currency, subtotal, tax_total, total, version
        )
        select
            :id, organization_id, id, 'invoice', :vendor,
            :number, 'USD', :total, 0, :total, 1
        from documents where id = :document_id
        """,
        id=uuid.uuid4(),
        document_id=uuid.UUID(document_id),
        vendor=vendor,
        number=number,
        total=total,
    )


async def _seed_audit(
    database_url: str,
    *,
    organization_id: str,
    actor_id: str,
    resource_id: str,
    action: str,
) -> None:
    await execute(
        database_url,
        """
        insert into audit_logs (
            id, organization_id, actor_type, actor_id, action, resource_type,
            resource_id, metadata_json, request_id
        )
        values (
            :id, :organization_id, 'user', :actor_id, :action, 'document',
            :resource_id, '{}'::jsonb, :request_id
        )
        """,
        id=uuid.uuid4(),
        organization_id=uuid.UUID(organization_id),
        actor_id=uuid.UUID(actor_id),
        action=action,
        resource_id=uuid.UUID(resource_id),
        request_id=f"req-{action}",
    )


async def _seed_execution(
    database_url: str,
    *,
    organization_id: str,
    document_id: str,
    integration_id: str,
) -> tuple[str, str]:
    event_id = uuid.uuid4()
    execution_id = uuid.uuid4()
    await execute(
        database_url,
        """
        insert into outbox_events (
            id, organization_id, aggregate_type, aggregate_id, event_type,
            payload_json, status, attempts
        )
        values (
            :id, :organization_id, 'document', :document_id,
            'document.approved', '{}'::jsonb, 'failed', 3
        )
        """,
        id=event_id,
        organization_id=uuid.UUID(organization_id),
        document_id=uuid.UUID(document_id),
    )
    await execute(
        database_url,
        """
        insert into workflow_executions (
            id, organization_id, outbox_event_id, integration_id, status,
            attempt, started_at, finished_at, response_summary
        )
        values (
            :id, :organization_id, :event_id, :integration_id, 'failed',
            3, now(), now(), CAST(:summary AS jsonb)
        )
        """,
        id=execution_id,
        organization_id=uuid.UUID(organization_id),
        event_id=event_id,
        integration_id=uuid.UUID(integration_id),
        summary=json.dumps({"error": "previous failure"}),
    )
    return str(execution_id), str(event_id)


async def _add_member(
    database_url: str,
    organization_id: str,
    client: AsyncClient,
    *,
    role: str,
    email: str,
) -> None:
    assert (await register(client, email=email)).status_code == 201
    me = await client.get(f"{BASE}/users/me")
    await execute(
        database_url,
        """
        insert into organization_members (id, organization_id, user_id, role, status)
        values (:id, :organization_id, :user_id, :role, 'active')
        """,
        id=uuid.uuid4(),
        organization_id=uuid.UUID(organization_id),
        user_id=uuid.UUID(me.json()["id"]),
        role=role,
    )


@pytest.fixture
async def tenants(
    storage_app_factory: object,
    test_database_url: str,
) -> AsyncIterator[TenantState]:
    app = storage_app_factory(integration_encryption_key=INTEGRATION_KEY)  # type: ignore[operator]
    async with client_for(app) as owner_a, client_for(app) as owner_b:
        org_a = await create_org(owner_a, email="tenant-a@example.com", name="Tenant A")
        org_b = await create_org(owner_b, email="tenant-b@example.com", name="Tenant B")
        user_a = (await owner_a.get(f"{BASE}/users/me")).json()["id"]
        user_b = (await owner_b.get(f"{BASE}/users/me")).json()["id"]

        document_a = (await upload_invoice(owner_a, org_a, filename="tenant-a.pdf")).json()["id"]
        document_b = (await upload_invoice(owner_b, org_b, filename="tenant-b.pdf")).json()["id"]

        for document_id in (document_a, document_b):
            await execute(
                test_database_url,
                "update documents set status = 'pending_approval', version = 2 where id = :id",
                id=uuid.UUID(document_id),
            )

        await _seed_invoice(
            test_database_url,
            document_a,
            vendor="Alpha Supplies Ltd",
            number="ALPHA-2026-001",
            total="110.00",
        )
        await _seed_invoice(
            test_database_url,
            document_b,
            vendor="Beta Supplies Ltd",
            number="BETA-2026-001",
            total="220.00",
        )
        await execute(
            test_database_url,
            """
            insert into extraction_runs (
                id, document_id, provider, model, schema_version, status, page_count
            )
            values (:id, :document_id, 'test', 'test-model', '1.0', 'succeeded', 1)
            """,
            id=uuid.uuid4(),
            document_id=uuid.UUID(document_a),
        )
        await _seed_audit(
            test_database_url,
            organization_id=org_a,
            actor_id=user_a,
            resource_id=document_a,
            action="document.approved",
        )
        await _seed_audit(
            test_database_url,
            organization_id=org_b,
            actor_id=user_b,
            resource_id=document_b,
            action="document.rejected",
        )

        integration_a = (
            await post(
                owner_a,
                f"{BASE}/organizations/{org_a}/integrations",
                json=INTEGRATION_PAYLOAD,
            )
        ).json()["id"]
        integration_b = (
            await post(
                owner_b,
                f"{BASE}/organizations/{org_b}/integrations",
                json=INTEGRATION_PAYLOAD_B,
            )
        ).json()["id"]

        execution_a, event_a = await _seed_execution(
            test_database_url,
            organization_id=org_a,
            document_id=document_a,
            integration_id=integration_a,
        )
        execution_b, event_b = await _seed_execution(
            test_database_url,
            organization_id=org_b,
            document_id=document_b,
            integration_id=integration_b,
        )

        yield TenantState(
            app=app,
            owner_a=owner_a,
            owner_b=owner_b,
            org_a=org_a,
            org_b=org_b,
            user_a=user_a,
            user_b=user_b,
            document_a=document_a,
            document_b=document_b,
            integration_a=integration_a,
            integration_b=integration_b,
            execution_a=execution_a,
            execution_b=execution_b,
            event_a=event_a,
            event_b=event_b,
        )

    engine = getattr(app.state, "engine", None)
    if engine is not None:
        await engine.dispose()


async def _call(client: AsyncClient, case: RouteCase, values: dict[str, str]) -> Response:
    path = f"{BASE}{case.path.format(**values)}"
    kwargs: dict[str, Any] = {}
    if case.json is not None:
        kwargs["json"] = case.json
    if case.upload:
        kwargs["files"] = {"file": ("invoice.pdf", make_pdf(1), "application/pdf")}
    return await request_with_csrf(client, case.method, path, **kwargs)


ORG_SCOPED_CASES = [
    RouteCase("GET", "/organizations/{org}"),
    RouteCase("PATCH", "/organizations/{org}", json={"name": "Hijacked"}),
    RouteCase("GET", "/organizations/{org}/members"),
    RouteCase("POST", "/organizations/{org}/switch"),
    RouteCase("GET", "/organizations/{org}/approvals"),
    RouteCase("GET", "/organizations/{org}/audit-logs"),
    RouteCase("GET", "/organizations/{org}/documents"),
    RouteCase("POST", "/organizations/{org}/documents", upload=True),
    RouteCase("GET", "/organizations/{org}/integrations"),
    RouteCase("POST", "/organizations/{org}/integrations", json=INTEGRATION_PAYLOAD),
    RouteCase("GET", "/organizations/{org}/integrations/{integration}"),
    RouteCase(
        "PATCH",
        "/organizations/{org}/integrations/{integration}",
        json={"name": "Hijacked integration"},
    ),
    RouteCase("POST", "/organizations/{org}/integrations/{integration}/test"),
    RouteCase("GET", "/organizations/{org}/automation/executions"),
    RouteCase("GET", "/organizations/{org}/automation/executions/{execution}"),
    RouteCase(
        "POST",
        "/organizations/{org}/automation/executions/{execution}/retry",
    ),
]

DOCUMENT_SCOPED_CASES = [
    RouteCase("GET", "/documents/{document}"),
    RouteCase("GET", "/documents/{document}/content"),
    RouteCase("POST", "/documents/{document}/download-url"),
    RouteCase("GET", "/documents/{document}/extractions"),
    RouteCase("GET", "/documents/{document}/validation"),
    RouteCase("POST", "/documents/{document}/revalidate"),
    RouteCase("GET", "/documents/{document}/invoice"),
    RouteCase("PATCH", "/documents/{document}/invoice", json={"version": 1}),
    RouteCase("POST", "/documents/{document}/process"),
    RouteCase("POST", "/documents/{document}/retry"),
    RouteCase("POST", "/documents/{document}/submit-for-approval", json={"version": 2}),
    RouteCase("POST", "/documents/{document}/approve", json={"version": 2}),
    RouteCase("POST", "/documents/{document}/reject", json={"version": 2}),
]

MIXED_RESOURCE_CASES = [
    RouteCase("GET", "/organizations/{org}/integrations/{integration}"),
    RouteCase(
        "PATCH",
        "/organizations/{org}/integrations/{integration}",
        json={"name": "Hijacked integration"},
    ),
    RouteCase("POST", "/organizations/{org}/integrations/{integration}/test"),
    RouteCase("GET", "/organizations/{org}/automation/executions/{execution}"),
    RouteCase(
        "POST",
        "/organizations/{org}/automation/executions/{execution}/retry",
    ),
]


@pytest.mark.parametrize(
    "case",
    ORG_SCOPED_CASES,
    ids=lambda case: f"{case.method}-{case.path}",
)
async def test_cross_tenant_org_routes_are_hidden(
    tenants: TenantState,
    case: RouteCase,
) -> None:
    response = await _call(
        tenants.owner_b,
        case,
        {
            "org": tenants.org_a,
            "integration": tenants.integration_a,
            "execution": tenants.execution_a,
        },
    )

    assert response.status_code == case.expected, (case, response.text)


@pytest.mark.parametrize(
    "case",
    DOCUMENT_SCOPED_CASES,
    ids=lambda case: f"{case.method}-{case.path}",
)
async def test_cross_tenant_document_routes_are_hidden(
    tenants: TenantState,
    case: RouteCase,
) -> None:
    response = await _call(
        tenants.owner_b,
        case,
        {"document": tenants.document_a},
    )

    assert response.status_code == case.expected, (case, response.text)


@pytest.mark.parametrize(
    "case",
    MIXED_RESOURCE_CASES,
    ids=lambda case: f"{case.method}-{case.path}",
)
async def test_cross_tenant_mixed_paths_do_not_leak_foreign_ids(
    tenants: TenantState,
    case: RouteCase,
) -> None:
    """The caller owns the organization in the path but not the resource id."""
    response = await _call(
        tenants.owner_b,
        case,
        {
            "org": tenants.org_b,
            "integration": tenants.integration_a,
            "execution": tenants.execution_a,
        },
    )

    assert response.status_code == case.expected, (case, response.text)


async def test_cross_tenant_lists_only_show_own_records(tenants: TenantState) -> None:
    documents = await tenants.owner_b.get(f"{BASE}/organizations/{tenants.org_b}/documents")
    approvals = await tenants.owner_b.get(f"{BASE}/organizations/{tenants.org_b}/approvals")
    audit = await tenants.owner_b.get(f"{BASE}/organizations/{tenants.org_b}/audit-logs")
    integrations = await tenants.owner_b.get(f"{BASE}/organizations/{tenants.org_b}/integrations")
    executions = await tenants.owner_b.get(
        f"{BASE}/organizations/{tenants.org_b}/automation/executions"
    )
    organizations = await tenants.owner_b.get(f"{BASE}/organizations")

    assert documents.status_code == 200
    assert documents.json()["total"] == 1
    assert [item["id"] for item in documents.json()["items"]] == [tenants.document_b]

    assert approvals.status_code == 200
    assert approvals.json()["total"] == 1
    assert [item["document_id"] for item in approvals.json()["items"]] == [tenants.document_b]

    assert audit.status_code == 200
    assert audit.json()["total"] == 2
    assert {item["resource_id"] for item in audit.json()["items"]} == {tenants.document_b}

    assert integrations.status_code == 200
    assert [item["id"] for item in integrations.json()["items"]] == [tenants.integration_b]

    assert executions.status_code == 200
    assert executions.json()["total"] == 1
    assert [item["id"] for item in executions.json()["items"]] == [tenants.execution_b]

    assert organizations.status_code == 200
    assert organizations.json()["total"] == 1
    assert [item["id"] for item in organizations.json()["items"]] == [tenants.org_b]


async def test_active_org_cookie_cannot_select_a_foreign_organization(
    tenants: TenantState,
) -> None:
    session_token = tenants.owner_b.cookies.get("docuflow_session")
    assert session_token
    response = await tenants.owner_b.get(
        f"{BASE}/organizations/current",
        headers={"Cookie": (f"docuflow_session={session_token}; docuflow_org={tenants.org_a}")},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "no_active_organization"


async def test_cross_tenant_filters_cannot_probe_foreign_records(
    tenants: TenantState,
) -> None:
    audit = await tenants.owner_b.get(
        f"{BASE}/organizations/{tenants.org_b}/audit-logs",
        params={"resource_id": tenants.document_a},
    )
    approvals = await tenants.owner_b.get(
        f"{BASE}/organizations/{tenants.org_b}/approvals",
        params={"q": "Alpha Supplies"},
    )
    executions = await tenants.owner_b.get(
        f"{BASE}/organizations/{tenants.org_b}/automation/executions",
        params={"integration_id": tenants.integration_a},
    )

    assert audit.status_code == 200
    assert audit.json()["total"] == 0
    assert approvals.status_code == 200
    assert approvals.json()["total"] == 0
    assert executions.status_code == 200
    assert executions.json()["total"] == 0


async def test_callback_cannot_update_another_tenants_execution(
    tenants: TenantState,
    test_database_url: str,
) -> None:
    body = json.dumps(
        {
            "execution_id": tenants.execution_b,
            "event_id": tenants.event_b,
            "integration_id": tenants.integration_a,
            "attempt": 3,
            "status": "succeeded",
            "external_execution_id": "cross-tenant-attempt",
            "summary": {"message": "must not apply"},
        },
        separators=(",", ":"),
    ).encode("utf-8")
    timestamp = str(int(datetime.now(UTC).timestamp()))
    signature = hmac.new(
        INTEGRATION_PAYLOAD["signing_secret"].encode("utf-8"),
        b"v1." + timestamp.encode("ascii") + b"." + body,
        hashlib.sha256,
    ).hexdigest()

    response = await tenants.owner_b.post(
        f"{BASE}/automation/callbacks/n8n",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-DocuFlow-Callback-Timestamp": timestamp,
            "X-DocuFlow-Callback-Signature": f"v1={signature}",
        },
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "execution_not_found"
    status = await scalar(
        test_database_url,
        "select status from workflow_executions where id = :id",
        id=uuid.UUID(tenants.execution_b),
    )
    assert status == "failed"


VIEWER_FORBIDDEN = [
    RouteCase("PATCH", "/organizations/{org}", expected=403, json={"name": "Hijacked"}),
    RouteCase("POST", "/organizations/{org}/documents", expected=403, upload=True),
    RouteCase("POST", "/documents/{document}/process", expected=403),
    RouteCase("POST", "/documents/{document}/retry", expected=403),
    RouteCase("POST", "/documents/{document}/revalidate", expected=403),
    RouteCase("DELETE", "/documents/{document}", expected=403),
    RouteCase(
        "PATCH",
        "/documents/{document}/invoice",
        expected=403,
        json={"version": 2},
    ),
    RouteCase(
        "POST",
        "/documents/{document}/submit-for-approval",
        expected=403,
        json={"version": 2},
    ),
    RouteCase(
        "POST",
        "/documents/{document}/approve",
        expected=403,
        json={"version": 2},
    ),
    RouteCase(
        "POST",
        "/documents/{document}/reject",
        expected=403,
        json={"version": 2},
    ),
    RouteCase("GET", "/organizations/{org}/approvals", expected=403),
    RouteCase("GET", "/organizations/{org}/audit-logs", expected=403),
    RouteCase("GET", "/organizations/{org}/integrations", expected=403),
    RouteCase(
        "POST",
        "/organizations/{org}/integrations",
        expected=403,
        json=INTEGRATION_PAYLOAD,
    ),
    RouteCase(
        "GET",
        "/organizations/{org}/integrations/{integration}",
        expected=403,
    ),
    RouteCase("GET", "/organizations/{org}/automation/executions", expected=403),
    RouteCase(
        "POST",
        "/organizations/{org}/automation/executions/{execution}/retry",
        expected=403,
    ),
]

REVIEWER_FORBIDDEN = [
    RouteCase("PATCH", "/organizations/{org}", expected=403, json={"name": "Hijacked"}),
    RouteCase("GET", "/organizations/{org}/approvals", expected=403),
    RouteCase("DELETE", "/documents/{document}", expected=403),
    RouteCase(
        "POST",
        "/documents/{document}/approve",
        expected=403,
        json={"version": 2},
    ),
    RouteCase(
        "POST",
        "/documents/{document}/reject",
        expected=403,
        json={"version": 2},
    ),
    RouteCase("GET", "/organizations/{org}/integrations", expected=403),
    RouteCase(
        "POST",
        "/organizations/{org}/integrations",
        expected=403,
        json=INTEGRATION_PAYLOAD,
    ),
    RouteCase("GET", "/organizations/{org}/automation/executions", expected=403),
    RouteCase(
        "POST",
        "/organizations/{org}/automation/executions/{execution}/retry",
        expected=403,
    ),
]

APPROVER_FORBIDDEN = [
    RouteCase("PATCH", "/organizations/{org}", expected=403, json={"name": "Hijacked"}),
    RouteCase("DELETE", "/documents/{document}", expected=403),
    RouteCase(
        "PATCH",
        "/documents/{document}/invoice",
        expected=403,
        json={"version": 2},
    ),
    RouteCase(
        "POST",
        "/documents/{document}/submit-for-approval",
        expected=403,
        json={"version": 2},
    ),
    RouteCase("GET", "/organizations/{org}/integrations", expected=403),
    RouteCase(
        "POST",
        "/organizations/{org}/integrations",
        expected=403,
        json=INTEGRATION_PAYLOAD,
    ),
    RouteCase("GET", "/organizations/{org}/automation/executions", expected=403),
    RouteCase(
        "POST",
        "/organizations/{org}/automation/executions/{execution}/retry",
        expected=403,
    ),
]


async def _assert_forbidden(
    client: AsyncClient,
    cases: list[RouteCase],
    values: dict[str, str],
) -> None:
    for case in cases:
        response = await _call(client, case, values)
        assert response.status_code == case.expected, (
            case.method,
            f"{BASE}{case.path.format(**values)}",
            response.url,
            response.text,
        )


async def test_viewer_cannot_cross_object_level_permissions(
    tenants: TenantState,
    test_database_url: str,
) -> None:
    async with client_for(tenants.app) as viewer:
        await _add_member(
            test_database_url,
            tenants.org_a,
            viewer,
            role="viewer",
            email="matrix-viewer@example.com",
        )
        await _assert_forbidden(
            viewer,
            VIEWER_FORBIDDEN,
            {
                "org": tenants.org_a,
                "document": tenants.document_a,
                "integration": tenants.integration_a,
                "execution": tenants.execution_a,
            },
        )

        allowed_reads = [
            f"{BASE}/organizations/{tenants.org_a}",
            f"{BASE}/organizations/{tenants.org_a}/members",
            f"{BASE}/organizations/{tenants.org_a}/documents",
            f"{BASE}/documents/{tenants.document_a}",
            f"{BASE}/documents/{tenants.document_a}/content",
            f"{BASE}/documents/{tenants.document_a}/extractions",
            f"{BASE}/documents/{tenants.document_a}/validation",
            f"{BASE}/documents/{tenants.document_a}/invoice",
        ]
        for path in allowed_reads:
            assert (await viewer.get(path)).status_code == 200, path


async def test_reviewer_cannot_decide_or_manage_integrations(
    tenants: TenantState,
    test_database_url: str,
) -> None:
    async with client_for(tenants.app) as reviewer:
        await _add_member(
            test_database_url,
            tenants.org_a,
            reviewer,
            role="reviewer",
            email="matrix-reviewer@example.com",
        )
        await _assert_forbidden(
            reviewer,
            REVIEWER_FORBIDDEN,
            {
                "org": tenants.org_a,
                "document": tenants.document_a,
                "integration": tenants.integration_a,
                "execution": tenants.execution_a,
            },
        )

        assert (
            await reviewer.get(f"{BASE}/organizations/{tenants.org_a}/audit-logs")
        ).status_code == 200
        assert (await reviewer.get(f"{BASE}/documents/{tenants.document_a}")).status_code == 200


async def test_approver_cannot_edit_or_submit_documents(
    tenants: TenantState,
    test_database_url: str,
) -> None:
    async with client_for(tenants.app) as approver:
        await _add_member(
            test_database_url,
            tenants.org_a,
            approver,
            role="approver",
            email="matrix-approver@example.com",
        )
        await _assert_forbidden(
            approver,
            APPROVER_FORBIDDEN,
            {
                "org": tenants.org_a,
                "document": tenants.document_a,
                "integration": tenants.integration_a,
                "execution": tenants.execution_a,
            },
        )

        assert (
            await approver.get(f"{BASE}/organizations/{tenants.org_a}/approvals")
        ).status_code == 200
        assert (
            await approver.get(f"{BASE}/organizations/{tenants.org_a}/audit-logs")
        ).status_code == 200
        assert (await approver.get(f"{BASE}/documents/{tenants.document_a}")).status_code == 200
