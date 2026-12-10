"""Review transition endpoint tests."""

import uuid

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org, upload_invoice
from tests.helpers import client_for, execute, post, register, request_with_csrf, scalar

BASE = "/api/v1"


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


async def _upload(client: AsyncClient) -> tuple[str, str]:
    organization_id = await create_org(client)
    response = await upload_invoice(client, organization_id)
    assert response.status_code == 201
    return organization_id, str(response.json()["id"])


async def _set_status(
    database_url: str,
    document_id: str,
    status: str,
    *,
    version: int = 1,
) -> None:
    await execute(
        database_url,
        "update documents set status = :status, version = :version where id = :id",
        status=status,
        version=version,
        id=uuid.UUID(document_id),
    )


async def _add_invoice(database_url: str, document_id: str) -> None:
    await execute(
        database_url,
        """
        insert into invoices (
            id, organization_id, document_id, document_type, vendor_name,
            invoice_number, currency, subtotal, tax_total, total, version,
            created_at, updated_at
        )
        select
            :id, organization_id, id, 'invoice', 'Demo Supplies Ltd',
            'DEMO-2026-001', 'USD', 100, 5, 105, 1, now(), now()
        from documents where id = :document_id
        on conflict (document_id) do nothing
        """,
        id=uuid.uuid4(),
        document_id=uuid.UUID(document_id),
    )


async def _add_member(
    database_url: str,
    organization_id: str,
    client: AsyncClient,
    *,
    role: str,
    email: str,
) -> None:
    assert (await register(client, email=email)).status_code == 201
    me = await client.get("/api/v1/users/me")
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


async def _action(
    client: AsyncClient,
    document_id: str,
    action: str,
    *,
    version: int = 1,
    comment: str | None = None,
    headers: dict[str, str] | None = None,
) -> object:
    body: dict[str, object] = {"version": version}
    if comment is not None:
        body["comment"] = comment
    return await post(
        client,
        f"{BASE}/documents/{document_id}/{action}",
        json=body,
        headers=headers or {},
    )


async def test_owner_submits_and_approver_approves(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "review_required")
    await _add_invoice(test_database_url, document_id)

    submitted = await _action(client, document_id, "submit-for-approval")

    assert submitted.status_code == 200
    assert submitted.json()["status"] == "pending_approval"
    assert submitted.json()["version"] == 2

    async with client_for(app) as approver:
        await _add_member(
            test_database_url,
            organization_id,
            approver,
            role="approver",
            email="approver@example.com",
        )
        approved = await _action(approver, document_id, "approve", version=2)

    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["version"] == 3


async def test_reviewer_can_submit_but_not_approve(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "review_required")

    async with client_for(app) as reviewer:
        await _add_member(
            test_database_url,
            organization_id,
            reviewer,
            role="reviewer",
            email="reviewer@example.com",
        )
        submitted = await _action(reviewer, document_id, "submit-for-approval")
        denied = await _action(reviewer, document_id, "approve", version=2)

    assert submitted.status_code == 200
    assert submitted.json()["status"] == "pending_approval"
    assert denied.status_code == 403


async def test_approver_can_reject_from_review(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "review_required")
    await _add_invoice(test_database_url, document_id)

    async with client_for(app) as approver:
        await _add_member(
            test_database_url,
            organization_id,
            approver,
            role="approver",
            email="approver2@example.com",
        )
        rejected = await _action(approver, document_id, "reject")

    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["version"] == 2


async def test_approver_can_reject_pending_document(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "pending_approval", version=2)
    await _add_invoice(test_database_url, document_id)

    async with client_for(app) as approver:
        await _add_member(
            test_database_url,
            organization_id,
            approver,
            role="approver",
            email="approver3@example.com",
        )
        rejected = await _action(approver, document_id, "reject", version=2)

    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"


async def test_idempotent_approval_replays_without_duplicate(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "pending_approval", version=2)
    await _add_invoice(test_database_url, document_id)

    async with client_for(app) as approver:
        await _add_member(
            test_database_url,
            organization_id,
            approver,
            role="approver",
            email="approver-idempotent@example.com",
        )
        first = await _action(
            approver,
            document_id,
            "approve",
            version=2,
            comment="Approved once",
            headers={"Idempotency-Key": "route-decision-1"},
        )
        second = await _action(
            approver,
            document_id,
            "approve",
            version=2,
            comment="Approved twice",
            headers={"Idempotency-Key": "route-decision-1"},
        )

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()
    assert first.json()["status"] == "approved"
    assert (
        await scalar(
            test_database_url,
            "select count(*) from approvals where document_id = :id",
            id=uuid.UUID(document_id),
        )
        == 1
    )
    assert (
        await scalar(
            test_database_url,
            "select decision from approvals where document_id = :id",
            id=uuid.UUID(document_id),
        )
        == "approved"
    )
    assert (
        await scalar(
            test_database_url,
            "select invoice_version from approvals where document_id = :id",
            id=uuid.UUID(document_id),
        )
        == 1
    )
    assert (
        await scalar(
            test_database_url,
            "select comment from approvals where document_id = :id",
            id=uuid.UUID(document_id),
        )
        == "Approved once"
    )


async def test_idempotency_key_cannot_be_reused_across_actions(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "review_required")
    await _add_invoice(test_database_url, document_id)
    headers = {"Idempotency-Key": "route-cross-action"}

    submitted = await _action(
        client,
        document_id,
        "submit-for-approval",
        headers=headers,
    )

    async with client_for(app) as approver:
        await _add_member(
            test_database_url,
            organization_id,
            approver,
            role="approver",
            email="approver-cross@example.com",
        )
        reused = await _action(
            approver,
            document_id,
            "approve",
            version=2,
            headers=headers,
        )

    assert submitted.status_code == 200
    assert reused.status_code == 409
    assert reused.json()["error"]["code"] == "idempotency_conflict"


async def test_decision_without_invoice_conflicts(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "pending_approval", version=2)

    async with client_for(app) as approver:
        await _add_member(
            test_database_url,
            organization_id,
            approver,
            role="approver",
            email="approver-no-invoice@example.com",
        )
        response = await _action(approver, document_id, "approve", version=2)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invoice_not_found"


@pytest.mark.parametrize(
    ("role", "action", "status"),
    [
        ("viewer", "submit-for-approval", "review_required"),
        ("viewer", "approve", "pending_approval"),
        ("viewer", "reject", "review_required"),
        ("approver", "submit-for-approval", "review_required"),
        ("reviewer", "approve", "pending_approval"),
        ("reviewer", "reject", "review_required"),
    ],
)
async def test_role_denials(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
    role: str,
    action: str,
    status: str,
) -> None:
    client, app = storage_client
    organization_id, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, status)

    async with client_for(app) as member:
        await _add_member(
            test_database_url,
            organization_id,
            member,
            role=role,
            email=f"{role}-{action}@example.com",
        )
        response = await _action(member, document_id, action)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


async def test_illegal_transition_returns_conflict(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    organization_id, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "review_required")

    async with client_for(app) as approver:
        await _add_member(
            test_database_url,
            organization_id,
            approver,
            role="approver",
            email="approver4@example.com",
        )
        response = await _action(approver, document_id, "approve")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_transition"
    assert response.json()["error"]["details"] == {
        "current_status": "review_required",
        "target_status": "approved",
    }


async def test_stale_document_version_returns_conflict(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "review_required")

    response = await _action(client, document_id, "submit-for-approval", version=2)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "version_conflict"
    assert response.json()["error"]["details"] == {
        "current_version": 1,
        "provided_version": 2,
    }


async def test_cross_organization_transition_is_hidden(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, app = storage_client
    _, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "review_required")

    async with client_for(app) as outsider:
        assert (await register(outsider, email="outsider@example.com")).status_code == 201
        response = await _action(outsider, document_id, "submit-for-approval")

    assert response.status_code == 404


async def test_transition_requires_authentication(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    _, app = storage_client
    async with client_for(app) as anonymous:
        response = await request_with_csrf(
            anonymous,
            "POST",
            f"{BASE}/documents/{uuid.uuid4()}/submit-for-approval",
            json={"version": 1},
        )

    assert response.status_code == 401


async def test_transition_requires_csrf(
    storage_client: tuple[AsyncClient, FastAPI],
    test_database_url: str,
) -> None:
    client, _ = storage_client
    _, document_id = await _upload(client)
    await _set_status(test_database_url, document_id, "review_required")

    response = await client.post(
        f"{BASE}/documents/{document_id}/submit-for-approval",
        json={"version": 1},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"
