"""Invitation and member management tests."""

import re

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from tests.document_helpers import create_org
from tests.helpers import client_for, post, register, request_with_csrf

BASE = "/api/v1"


class RecordingEmailSender:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    async def send(self, *, to: str, subject: str, text: str) -> None:
        self.messages.append({"to": to, "subject": subject, "text": text})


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
                    "TRUNCATE TABLE auth_tokens, invitations, documents, jobs, "
                    "organization_members, sessions, users, organizations "
                    "RESTART IDENTITY CASCADE"
                )
            )
    finally:
        await engine.dispose()


def _token(text_value: str) -> str:
    match = re.search(r"/accept-invitation\?token=([A-Za-z0-9_-]+)", text_value)
    assert match is not None, text_value
    return match.group(1)


def _invitation_token(messages: list[dict[str, str]]) -> str:
    invitation = next(message for message in messages if "Invitation" in message["subject"])
    return _token(invitation["text"])


async def test_owner_invites_revokes_and_member_accepts(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    owner, app = storage_client
    sender = RecordingEmailSender()
    app.state.email_sender = sender
    organization_id = await create_org(owner)

    created = await post(
        owner,
        f"{BASE}/organizations/{organization_id}/invitations",
        json={"email": "teammate@example.com", "role": "reviewer"},
    )
    assert created.status_code == 201
    invitation = created.json()
    assert invitation["status"] == "pending"
    assert any("Invitation" in message["subject"] for message in sender.messages)
    token = _invitation_token(sender.messages)

    listed = await owner.get(f"{BASE}/organizations/{organization_id}/invitations")
    assert listed.status_code == 200
    assert listed.json()["items"][0]["email"] == "teammate@example.com"

    async with client_for(app) as teammate:
        assert (await register(teammate, email="teammate@example.com")).status_code == 201
        accepted = await post(
            teammate,
            f"{BASE}/invitations/accept",
            json={"token": token},
        )
        assert accepted.status_code == 200
        assert accepted.json()["organization_id"] == organization_id
        assert accepted.json()["role"] == "reviewer"

        membership = await teammate.get(f"{BASE}/organizations/{organization_id}")
        assert membership.status_code == 200
        assert membership.json()["role"] == "reviewer"

    pending = await owner.get(f"{BASE}/organizations/{organization_id}/invitations")
    assert pending.json()["items"] == []


async def test_revoke_pending_invitation(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    owner, app = storage_client
    sender = RecordingEmailSender()
    app.state.email_sender = sender
    organization_id = await create_org(owner)

    created = await post(
        owner,
        f"{BASE}/organizations/{organization_id}/invitations",
        json={"email": "revoke@example.com", "role": "viewer"},
    )
    assert created.status_code == 201
    invitation_id = created.json()["id"]

    revoked = await request_with_csrf(
        owner,
        "DELETE",
        f"{BASE}/organizations/{organization_id}/invitations/{invitation_id}",
    )
    assert revoked.status_code == 204

    listed = await owner.get(f"{BASE}/organizations/{organization_id}/invitations")
    assert listed.json()["items"] == []


async def test_cross_email_acceptance_is_rejected(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    owner, app = storage_client
    sender = RecordingEmailSender()
    app.state.email_sender = sender
    organization_id = await create_org(owner)

    created = await post(
        owner,
        f"{BASE}/organizations/{organization_id}/invitations",
        json={"email": "invited@example.com", "role": "viewer"},
    )
    token = _invitation_token(sender.messages)
    assert created.status_code == 201

    async with client_for(app) as outsider:
        assert (await register(outsider, email="other@example.com")).status_code == 201
        response = await post(
            outsider,
            f"{BASE}/invitations/accept",
            json={"token": token},
        )
        assert response.status_code == 403


async def test_member_role_change_and_remove(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    owner, app = storage_client
    sender = RecordingEmailSender()
    app.state.email_sender = sender
    organization_id = await create_org(owner)

    created = await post(
        owner,
        f"{BASE}/organizations/{organization_id}/invitations",
        json={"email": "member@example.com", "role": "viewer"},
    )
    token = _invitation_token(sender.messages)
    assert created.status_code == 201

    async with client_for(app) as member:
        assert (await register(member, email="member@example.com")).status_code == 201
        accepted = await post(
            member,
            f"{BASE}/invitations/accept",
            json={"token": token},
        )
        assert accepted.status_code == 200
        user_id = (await member.get(f"{BASE}/users/me")).json()["id"]

    updated = await request_with_csrf(
        owner,
        "PATCH",
        f"{BASE}/organizations/{organization_id}/members/{user_id}",
        json={"role": "approver"},
    )
    assert updated.status_code == 200
    assert updated.json()["role"] == "approver"

    removed = await request_with_csrf(
        owner,
        "DELETE",
        f"{BASE}/organizations/{organization_id}/members/{user_id}",
    )
    assert removed.status_code == 204

    members = await owner.get(f"{BASE}/organizations/{organization_id}/members")
    assert members.json()["total"] == 1


async def test_last_owner_cannot_be_removed(
    storage_client: tuple[AsyncClient, FastAPI],
) -> None:
    owner, _ = storage_client
    organization_id = await create_org(owner)
    me = await owner.get(f"{BASE}/users/me")
    response = await request_with_csrf(
        owner,
        "DELETE",
        f"{BASE}/organizations/{organization_id}/members/{me.json()['id']}",
    )
    assert response.status_code in {403, 409}
