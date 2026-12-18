"""`RefreshTokenRepository` on Postgres."""

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.tables import refresh_tokens
from core.domain.users import RefreshRecord


class SqlRefreshTokenRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add(self, record: RefreshRecord) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                insert(refresh_tokens).values(
                    id=record.id,
                    family_id=record.family_id,
                    user_id=record.user_id,
                    token_hash=record.token_hash,
                    token_version=record.token_version,
                    expires_at=record.expires_at,
                    created_at=record.created_at,
                )
            )
