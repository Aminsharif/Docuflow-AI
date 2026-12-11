"""Email verification and password reset tests."""

import re

from fastapi import FastAPI
from httpx import AsyncClient
from tests.helpers import PASSWORD, post, register

from app.core.config import Settings
from app.email import SMTPEmailSender, create_email_sender

BASE = "/api/v1"


class RecordingEmailSender:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    async def send(self, *, to: str, subject: str, text: str) -> None:
        self.messages.append({"to": to, "subject": subject, "text": text})


def _token_from(text: str, path: str) -> str:
    match = re.search(rf"{re.escape(path)}\?token=([A-Za-z0-9_-]+)", text)
    assert match is not None, text
    return match.group(1)


async def test_register_sends_verification_and_token_is_single_use(
    auth_app: FastAPI,
    auth_client: AsyncClient,
) -> None:
    sender = RecordingEmailSender()
    auth_app.state.email_sender = sender

    registered = await register(auth_client, email="verify@example.com")
    assert registered.status_code == 201
    assert registered.json()["email_verified_at"] is None
    assert len(sender.messages) == 1
    token = _token_from(sender.messages[0]["text"], "/verify-email")

    verified = await post(
        auth_client,
        f"{BASE}/auth/verify-email",
        json={"token": token},
    )
    assert verified.status_code == 200
    assert verified.json()["email_verified_at"] is not None

    replay = await post(
        auth_client,
        f"{BASE}/auth/verify-email",
        json={"token": token},
    )
    assert replay.status_code == 400


async def test_password_reset_updates_password_and_revokes_sessions(
    auth_app: FastAPI,
    auth_client: AsyncClient,
) -> None:
    sender = RecordingEmailSender()
    auth_app.state.email_sender = sender

    assert (await register(auth_client, email="reset@example.com")).status_code == 201
    sender.messages.clear()

    requested = await post(
        auth_client,
        f"{BASE}/auth/forgot-password",
        json={"email": "reset@example.com"},
    )
    assert requested.status_code == 202
    assert len(sender.messages) == 1
    token = _token_from(sender.messages[0]["text"], "/reset-password")

    new_password = "new-correct-horse-battery"
    reset = await post(
        auth_client,
        f"{BASE}/auth/reset-password",
        json={"token": token, "new_password": new_password},
    )
    assert reset.status_code == 204

    old_login = await post(
        auth_client,
        f"{BASE}/auth/login",
        json={"email": "reset@example.com", "password": PASSWORD},
    )
    assert old_login.status_code == 401

    new_login = await post(
        auth_client,
        f"{BASE}/auth/login",
        json={"email": "reset@example.com", "password": new_password},
    )
    assert new_login.status_code == 200

    replay = await post(
        auth_client,
        f"{BASE}/auth/reset-password",
        json={"token": token, "new_password": "another-password-123"},
    )
    assert replay.status_code == 400


async def test_forgot_password_is_generic_for_unknown_accounts(
    auth_app: FastAPI,
    auth_client: AsyncClient,
) -> None:
    sender = RecordingEmailSender()
    auth_app.state.email_sender = sender

    response = await post(
        auth_client,
        f"{BASE}/auth/forgot-password",
        json={"email": "missing@example.com"},
    )
    assert response.status_code == 202
    assert len(sender.messages) == 0


def test_create_email_sender_supports_smtp() -> None:
    settings = Settings(
        email_provider="smtp",
        smtp_host="mail.example.com",
        smtp_port=465,
        smtp_secure=True,
        smtp_from="DocuFlow <info@example.com>",
    )
    assert isinstance(create_email_sender(settings), SMTPEmailSender)
