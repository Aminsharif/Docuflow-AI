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
from app.models import User, UserSession
from app.repositories.sessions import SessionRepository
from app.repositories.users import UserRepository

_INVALID_CREDENTIALS = "Invalid email or password."
_TOUCH_INTERVAL = timedelta(seconds=60)


@dataclass(frozen=True)
class AuthenticatedUser:
    user: User
    session: UserSession


class AuthService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._db = session
        self._settings = settings
        self._users = UserRepository(session)
        self._sessions = SessionRepository(session)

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
