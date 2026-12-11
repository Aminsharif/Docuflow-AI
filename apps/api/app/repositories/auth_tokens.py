"""Authentication token persistence."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuthToken


class AuthTokenRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        purpose: str,
        token_hash: str,
        expires_at: datetime,
    ) -> AuthToken:
        row = AuthToken(
            user_id=user_id,
            purpose=purpose,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        self._session.add(row)
        await self._session.flush()
        return row

    async def get_active(self, *, purpose: str, token_hash: str) -> AuthToken | None:
        now = datetime.now(UTC)
        return await self._session.scalar(
            select(AuthToken).where(
                AuthToken.purpose == purpose,
                AuthToken.token_hash == token_hash,
                AuthToken.used_at.is_(None),
                AuthToken.expires_at > now,
            )
        )

    async def invalidate_for_user(self, *, user_id: uuid.UUID, purpose: str) -> None:
        await self._session.execute(
            update(AuthToken)
            .where(
                AuthToken.user_id == user_id,
                AuthToken.purpose == purpose,
                AuthToken.used_at.is_(None),
            )
            .values(used_at=datetime.now(UTC))
        )
