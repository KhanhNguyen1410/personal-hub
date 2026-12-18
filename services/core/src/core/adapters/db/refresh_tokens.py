"""`RefreshTokenRepository` on Postgres."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import RowMapping, insert, select, update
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

    async def consume(self, token_hash: bytes, *, now: datetime) -> RefreshRecord | None:
        # WATCH: một câu UPDATE ... RETURNING. Chỉ một trong hai request đồng thời thấy
        # `used_at IS NULL`; request kia nhận 0 dòng (Postgres khoá dòng cho tới khi commit).
        statement = (
            update(refresh_tokens)
            .where(
                refresh_tokens.c.token_hash == token_hash,
                refresh_tokens.c.used_at.is_(None),
                refresh_tokens.c.revoked_at.is_(None),
                refresh_tokens.c.expires_at > now,
            )
            .values(used_at=now)
            .returning(*refresh_tokens.c)
        )
        async with self._engine.begin() as conn:
            row = (await conn.execute(statement)).mappings().first()
        return _to_record(row) if row else None

    async def find(self, token_hash: bytes) -> RefreshRecord | None:
        async with self._engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        select(refresh_tokens).where(refresh_tokens.c.token_hash == token_hash)
                    )
                )
                .mappings()
                .first()
            )
        return _to_record(row) if row else None

    async def revoke_family(self, family_id: uuid.UUID, *, now: datetime) -> None:
        await self._revoke(refresh_tokens.c.family_id == family_id, now)

    async def revoke_all_for_user(self, user_id: uuid.UUID, *, now: datetime) -> None:
        await self._revoke(refresh_tokens.c.user_id == user_id, now)

    async def _revoke(self, condition: Any, now: datetime) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                update(refresh_tokens)
                .where(condition, refresh_tokens.c.revoked_at.is_(None))
                .values(revoked_at=now)
            )


def _to_record(row: RowMapping) -> RefreshRecord:
    return RefreshRecord(
        id=row["id"],
        family_id=row["family_id"],
        user_id=row["user_id"],
        token_hash=bytes(row["token_hash"]),
        token_version=row["token_version"],
        expires_at=row["expires_at"],
        created_at=row["created_at"],
        used_at=row["used_at"],
        revoked_at=row["revoked_at"],
    )
