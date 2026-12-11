"""Transactional email sender implementations."""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from typing import Protocol

import anyio

from app.core.config import Settings

logger = logging.getLogger(__name__)


class EmailSender(Protocol):
    async def send(self, *, to: str, subject: str, text: str) -> None: ...


class ConsoleEmailSender:
    """Development sender that records the event without writing the body."""

    async def send(self, *, to: str, subject: str, text: str) -> None:
        logger.info("email_console", extra={"recipient": to, "subject": subject})


class SMTPEmailSender:
    def __init__(self, settings: Settings) -> None:
        if not settings.smtp_host:
            raise ValueError("SMTP_HOST is required for the SMTP email provider.")
        self._host = settings.smtp_host
        self._port = settings.smtp_port
        self._secure = settings.smtp_secure
        self._user = settings.smtp_user
        self._password = settings.smtp_password or ""
        self._from = settings.smtp_from or settings.email_from or ""
        self._reply_to = settings.email_reply_to
        if not self._from:
            raise ValueError("SMTP_FROM or EMAIL_FROM is required for the SMTP provider.")
        self._timeout = 20

    async def send(self, *, to: str, subject: str, text: str) -> None:
        await anyio.to_thread.run_sync(
            self._send_sync,
            to,
            subject,
            text,
        )

    def _send_sync(self, to: str, subject: str, text: str) -> None:
        message = EmailMessage()
        message["From"] = _format_address(self._from)
        message["To"] = to
        message["Subject"] = subject
        if self._reply_to:
            message["Reply-To"] = _format_address(self._reply_to)
        message.set_content(text)

        if self._secure:
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                self._host,
                self._port,
                timeout=self._timeout,
                context=ssl.create_default_context(),
            )
        else:
            client = smtplib.SMTP(self._host, self._port, timeout=self._timeout)

        try:
            if not self._secure:
                client.starttls(context=ssl.create_default_context())
            if self._user:
                client.login(self._user, self._password)
            client.send_message(message, from_addr=parseaddr(self._from)[1])
        finally:
            try:
                client.quit()
            except Exception:
                client.close()


def _format_address(value: str) -> str:
    name, address = parseaddr(value)
    return formataddr((name, address)) if name else address


def create_email_sender(settings: Settings) -> EmailSender:
    if settings.email_provider == "smtp":
        return SMTPEmailSender(settings)
    return ConsoleEmailSender()
