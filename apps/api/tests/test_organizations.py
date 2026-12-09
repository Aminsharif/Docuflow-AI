"""Organization, membership and cross-tenant authorization tests."""

import uuid

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from tests.helpers import (
    client_for,
    execute,
    post,
    register,
    request_with_csrf,
    scalar,
)

ACTIVE_ORG_COOKIE = "docuflow_org"


@pytest.fixture(autouse=True)
async def signed_in_owner(auth_client: AsyncClient) -> None:
    response = await register(auth_client, email="user@example.com")
    assert response.status_code == 201


@pytest.fixture(autouse=True)
async def clean_organization_tables(
    test_database_url: str,
    migrated_database: None,
) -> None:
    yield
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "TRUNCATE TABLE invitations, organization_members, sessions, "
                    "users, organizations RESTART IDENTITY CASCADE"
                )
            )
    finally:
        await engine.dispose()


async def _create_organization(
    client: AsyncClient,
    name: str = "Acme Inc",
    **extra: object,
) -> object:
    return await post(
        client,
        "/api/v1/organizations",
        json={"name": name, **extra},
    )


async def _add_membership(
    database_url: str,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
    status: str = "active",
) -> None:
    await execute(
        database_url,
        """
        insert into organization_members (id, organization_id, user_id, role, status)
        values (:id, :organization_id, :user_id, :role, :status)
        """,
        id=uuid.uuid4(),
        organization_id=organization_id,
        user_id=user_id,
        role=role,
        status=status,
    )


async def test_create_organization_makes_creator_owner(
    auth_client: AsyncClient,
    test_database_url: str,
) -> None:
    response = await _create_organization(auth_client, "Acme Inc")

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Acme Inc"
    assert body["slug"] == "acme-inc"
    assert body["default_currency"] == "USD"
    assert body["role"] == "owner"
    assert auth_client.cookies.get(ACTIVE_ORG_COOKIE) == body["id"]

    role = await scalar(
        test_database_url,
        """
        select om.role from organization_members om
        join users u on u.id = om.user_id
        where om.organization_id = :organization_id and u.email = :email
        """,
        organization_id=uuid.UUID(body["id"]),
        email="user@example.com",
    )
    assert role == "owner"


async def test_list_returns_only_current_users_organizations(
    auth_app: FastAPI,
    auth_client: AsyncClient,
) -> None:
    assert (await _create_organization(auth_client, "Acme One")).status_code == 201
    assert (await _create_organization(auth_client, "Acme Two")).status_code == 201

    listing = await auth_client.get("/api/v1/organizations")
    assert listing.status_code == 200
    assert listing.json()["total"] == 2
    assert {item["name"] for item in listing.json()["items"]} == {"Acme One", "Acme Two"}
    assert all(item["role"] == "owner" for item in listing.json()["items"])

    async with client_for(auth_app) as other:
        registered = await register(other, email="other@example.com")
        assert registered.status_code == 201

        other_listing = await other.get("/api/v1/organizations")
        assert other_listing.status_code == 200
        assert other_listing.json()["items"] == []

        created = await _create_organization(other, "Other Org")
        assert created.status_code == 201
        updated = await other.get("/api/v1/organizations")
        assert updated.json()["total"] == 1
        assert updated.json()["items"][0]["name"] == "Other Org"


async def test_cross_organization_access_is_denied(
    auth_app: FastAPI,
    auth_client: AsyncClient,
) -> None:
    created = await _create_organization(auth_client, "Private Org")
    assert created.status_code == 201
    organization_id = created.json()["id"]

    async with client_for(auth_app) as other:
        assert (await register(other, email="intruder@example.com")).status_code == 201

        get_response = await other.get(f"/api/v1/organizations/{organization_id}")
        members_response = await other.get(f"/api/v1/organizations/{organization_id}/members")
        patch_response = await request_with_csrf(
            other,
            "PATCH",
            f"/api/v1/organizations/{organization_id}",
            json={"name": "Hijacked Org"},
        )
        switch_response = await request_with_csrf(
            other,
            "POST",
            f"/api/v1/organizations/{organization_id}/switch",
        )

        assert get_response.status_code == 404
        assert members_response.status_code == 404
        assert patch_response.status_code == 404
        assert switch_response.status_code == 404

    owner_read = await auth_client.get(f"/api/v1/organizations/{organization_id}")
    assert owner_read.status_code == 200
    assert owner_read.json()["name"] == "Private Org"


async def test_viewer_can_read_but_not_manage(
    auth_app: FastAPI,
    auth_client: AsyncClient,
    test_database_url: str,
) -> None:
    created = await _create_organization(auth_client, "Role Test Org")
    organization_id = uuid.UUID(created.json()["id"])

    async with client_for(auth_app) as viewer:
        assert (await register(viewer, email="viewer@example.com")).status_code == 201
        me = await viewer.get("/api/v1/users/me")
        viewer_id = uuid.UUID(me.json()["id"])

        await _add_membership(
            test_database_url,
            organization_id=organization_id,
            user_id=viewer_id,
            role="viewer",
        )

        read = await viewer.get(f"/api/v1/organizations/{organization_id}")
        assert read.status_code == 200
        assert read.json()["role"] == "viewer"

        members = await viewer.get(f"/api/v1/organizations/{organization_id}/members")
        assert members.status_code == 200
        assert members.json()["total"] == 2

        denied = await request_with_csrf(
            viewer,
            "PATCH",
            f"/api/v1/organizations/{organization_id}",
            json={"name": "Not Allowed"},
        )
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "forbidden"

        await execute(
            test_database_url,
            """
            update organization_members set role = 'admin'
            where organization_id = :organization_id and user_id = :user_id
            """,
            organization_id=organization_id,
            user_id=viewer_id,
        )

        promoted = await request_with_csrf(
            viewer,
            "PATCH",
            f"/api/v1/organizations/{organization_id}",
            json={"name": "Allowed Rename"},
        )
        assert promoted.status_code == 200
        assert promoted.json()["name"] == "Allowed Rename"


async def test_suspended_membership_is_denied(
    auth_app: FastAPI,
    auth_client: AsyncClient,
    test_database_url: str,
) -> None:
    created = await _create_organization(auth_client)
    organization_id = uuid.UUID(created.json()["id"])

    async with client_for(auth_app) as suspended:
        assert (await register(suspended, email="suspended@example.com")).status_code == 201
        me = await suspended.get("/api/v1/users/me")
        await _add_membership(
            test_database_url,
            organization_id=organization_id,
            user_id=uuid.UUID(me.json()["id"]),
            role="viewer",
            status="suspended",
        )

        response = await suspended.get(f"/api/v1/organizations/{organization_id}")
        assert response.status_code == 404


async def test_switch_and_current_organization(auth_client: AsyncClient) -> None:
    first = await _create_organization(auth_client, "First Org")
    second = await _create_organization(auth_client, "Second Org")
    first_id = first.json()["id"]
    second_id = second.json()["id"]

    assert auth_client.cookies.get(ACTIVE_ORG_COOKIE) == second_id

    switched = await post(auth_client, f"/api/v1/organizations/{first_id}/switch")
    assert switched.status_code == 200
    assert switched.json()["id"] == first_id
    assert auth_client.cookies.get(ACTIVE_ORG_COOKIE) == first_id

    current = await auth_client.get("/api/v1/organizations/current")
    assert current.status_code == 200
    assert current.json()["id"] == first_id


async def test_slug_conflicts_and_generated_suffix(
    auth_app: FastAPI,
    auth_client: AsyncClient,
) -> None:
    taken = await _create_organization(auth_client, "Acme", slug="acme")
    assert taken.status_code == 201

    async with client_for(auth_app) as other:
        assert (await register(other, email="slug@example.com")).status_code == 201

        conflict = await _create_organization(other, "Acme Duplicate", slug="acme")
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "slug_taken"

        generated = await _create_organization(other, "Acme")
        assert generated.status_code == 201
        assert generated.json()["slug"].startswith("acme-")
        assert generated.json()["slug"] != "acme"


async def test_member_list_and_pagination_bounds(auth_client: AsyncClient) -> None:
    created = await _create_organization(auth_client, "Members Org")
    organization_id = created.json()["id"]

    members = await auth_client.get(f"/api/v1/organizations/{organization_id}/members")
    assert members.status_code == 200
    body = members.json()
    assert body["total"] == 1
    assert body["items"][0]["role"] == "owner"
    assert body["items"][0]["email"] == "user@example.com"

    assert (
        await auth_client.get(f"/api/v1/organizations/{organization_id}/members?limit=0")
    ).status_code == 422
    assert (
        await auth_client.get(f"/api/v1/organizations/{organization_id}/members?limit=101")
    ).status_code == 422
    assert (
        await auth_client.get(f"/api/v1/organizations/{organization_id}/members?offset=-1")
    ).status_code == 422
    assert (await auth_client.get("/api/v1/organizations?limit=0")).status_code == 422


async def test_owner_can_update_organization(auth_client: AsyncClient) -> None:
    created = await _create_organization(auth_client, "Original Name")
    organization_id = created.json()["id"]

    updated = await request_with_csrf(
        auth_client,
        "PATCH",
        f"/api/v1/organizations/{organization_id}",
        json={"name": "Renamed Org", "default_currency": "EUR"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Renamed Org"
    assert updated.json()["default_currency"] == "EUR"

    empty = await request_with_csrf(
        auth_client,
        "PATCH",
        f"/api/v1/organizations/{organization_id}",
        json={},
    )
    assert empty.status_code == 422

    bad_currency = await request_with_csrf(
        auth_client,
        "PATCH",
        f"/api/v1/organizations/{organization_id}",
        json={"default_currency": "eur"},
    )
    assert bad_currency.status_code == 422
