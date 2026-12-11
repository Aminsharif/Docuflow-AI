"""Email package."""

from app.email.sender import (
    ConsoleEmailSender,
    EmailSender,
    SMTPEmailSender,
    create_email_sender,
)

__all__ = [
    "ConsoleEmailSender",
    "EmailSender",
    "SMTPEmailSender",
    "create_email_sender",
]
