"""Authentication domain services."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import (
    burn_password_check,
    generate_session_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.email import EmailSender, create_email_sender
from app.models import User, UserSession
from app.repositories.auth_tokens import AuthTokenRepository
from app.repositories.sessions import SessionRepository
from app.repositories.users import UserRepository

_INVALID_CREDENTIALS = "Invalid email or password."
_INVALID_TOKEN = "This link is invalid or has expired."
_TOUCH_INTERVAL = timedelta(seconds=60)
EMAIL_VERIFICATION = "email_verification"
PASSWORD_RESET = "password_reset"


@dataclass(frozen=True)
class AuthenticatedUser:
    user: User
    session: UserSession


class AuthService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        *,
        email_sender: EmailSender | None = None,
    ) -> None:
        self._db = session
        self._settings = settings
        self._users = UserRepository(session)
        self._sessions = SessionRepository(session)
        self._tokens = AuthTokenRepository(session)
        self._email = email_sender or create_email_sender(settings)

    async def register(
        self,
        *,
        email: str,
        password: str,
        display_name: str,
    ) -> User:
        normalized_email = email.strip().lower()
        if await self._users.get_by_email(normalized_email) is not None:
            raise AppError(
                "email_taken",
                "An account with this email already exists.",
                status_code=409,
            )

        try:
            user = await self._users.create(
                email=normalized_email,
                password_hash=hash_password(password),
                display_name=display_name.strip(),
            )
        except IntegrityError:
            await self._db.rollback()
            raise AppError(
                "email_taken",
                "An account with this email already exists.",
                status_code=409,
            ) from None

        await self._db.commit()
        await self._db.refresh(user)
        return user

    async def send_verification_email(self, user: User) -> None:
        if user.email_verified_at is not None:
            return
        token = generate_session_token()
        await self._tokens.invalidate_for_user(
            user_id=user.id,
            purpose=EMAIL_VERIFICATION,
        )
        await self._tokens.create(
            user_id=user.id,
            purpose=EMAIL_VERIFICATION,
            token_hash=hash_token(token),
            expires_at=datetime.now(UTC)
            + timedelta(minutes=self._settings.email_verification_ttl_minutes),
        )
        await self._db.commit()
        link = self._link("/verify-email", token)
        await self._email.send(
            to=user.email,
            subject="Verify your DocuFlow AI email",
            text=(
                f"Hello {user.display_name},\n\n"
                "Confirm your email address to finish setting up DocuFlow AI:\n\n"
                f"{link}\n\n"
                "If you did not create this account, you can ignore this message.\n"
            ),
        )

    async def verify_email(self, token: str) -> User:
        row = await self._tokens.get_active(
            purpose=EMAIL_VERIFICATION,
            token_hash=hash_token(token),
        )
        if row is None:
            raise AppError("invalid_token", _INVALID_TOKEN, status_code=400)
        user = await self._users.get_by_id(row.user_id)
        if user is None or user.status != "active":
            raise AppError("invalid_token", _INVALID_TOKEN, status_code=400)
        now = datetime.now(UTC)
        row.used_at = now
        user.email_verified_at = now
        await self._db.commit()
        await self._db.refresh(user)
        return user

    async def request_password_reset(self, email: str) -> bool:
        user = await self._users.get_by_email(email.strip().lower())
        if user is None or user.status != "active":
            return False
        token = generate_session_token()
        await self._tokens.invalidate_for_user(
            user_id=user.id,
            purpose=PASSWORD_RESET,
        )
        await self._tokens.create(
            user_id=user.id,
            purpose=PASSWORD_RESET,
            token_hash=hash_token(token),
            expires_at=datetime.now(UTC)
            + timedelta(minutes=self._settings.password_reset_ttl_minutes),
        )
        await self._db.commit()
        link = self._link("/reset-password", token)
        await self._email.send(
            to=user.email,
            subject="Reset your DocuFlow AI password",
            text=(
                f"Hello {user.display_name},\n\n"
                "Use this link to choose a new password:\n\n"
                f"{link}\n\n"
                f"The link expires in {self._settings.password_reset_ttl_minutes} minutes. "
                "If you did not request a reset, you can ignore this message.\n"
            ),
        )
        return True

    async def reset_password(self, token: str, new_password: str) -> User:
        row = await self._tokens.get_active(
            purpose=PASSWORD_RESET,
            token_hash=hash_token(token),
        )
        if row is None:
            raise AppError("invalid_token", _INVALID_TOKEN, status_code=400)
        user = await self._users.get_by_id(row.user_id)
        if user is None or user.status != "active":
            raise AppError("invalid_token", _INVALID_TOKEN, status_code=400)
        now = datetime.now(UTC)
        row.used_at = now
        user.password_hash = hash_password(new_password)
        await self._sessions.revoke_all_for_user(user.id, now)
        await self._db.commit()
        await self._db.refresh(user)
        return user

    def _link(self, path: str, token: str) -> str:
        base = self._settings.app_base_url.rstrip("/")
        return f"{base}{path}?token={token}"

    async def authenticate(self, *, email: str, password: str) -> User:
        normalized_email = email.strip().lower()
        user = await self._users.get_by_email(normalized_email)
        if user is None:
            burn_password_check(password)
            raise AppError(
                "invalid_credentials",
                _INVALID_CREDENTIALS,
                status_code=401,
            )

        if not verify_password(password, user.password_hash):
            raise AppError(
                "invalid_credentials",
                _INVALID_CREDENTIALS,
                status_code=401,
            )

        if user.status != "active":
            raise AppError(
                "invalid_credentials",
                _INVALID_CREDENTIALS,
                status_code=401,
            )

        return user

    async def start_session(
        self,
        user: User,
        *,
        user_agent: str | None,
        ip_hash: str | None,
    ) -> tuple[str, UserSession]:
        token = generate_session_token()
        expires_at = datetime.now(UTC) + timedelta(minutes=self._settings.session_ttl_minutes)
        row = await self._sessions.create(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=expires_at,
            user_agent=user_agent,
            ip_hash=ip_hash,
        )
        await self._db.commit()
        return token, row

    async def resolve_session(self, token: str) -> AuthenticatedUser:
        now = datetime.now(UTC)
        row = await self._sessions.get_active_by_token_hash(hash_token(token), now)
        if row is None:
            raise AppError(
                "unauthenticated",
                "Authentication is required.",
                status_code=401,
            )

        user = await self._users.get_by_id(row.user_id)
        if user is None or user.status != "active":
            raise AppError(
                "unauthenticated",
                "Authentication is required.",
                status_code=401,
            )

        if row.last_used_at is None or (now - row.last_used_at) > _TOUCH_INTERVAL:
            row.last_used_at = now
            await self._db.commit()

        return AuthenticatedUser(user=user, session=row)

    async def revoke_session(self, row: UserSession) -> None:
        if row.revoked_at is None:
            row.revoked_at = datetime.now(UTC)
            await self._db.commit()

    async def revoke_all_sessions(self, user_id: uuid.UUID) -> None:
        await self._sessions.revoke_all_for_user(user_id, datetime.now(UTC))
        await self._db.commit()
