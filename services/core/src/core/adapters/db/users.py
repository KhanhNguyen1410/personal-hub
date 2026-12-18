"""`UserRepository` on Postgres.

# JAVA≈: @Repository; SQLAlchemy Core ≈ JdbcTemplate, không phải JPA: không có entity tự theo dõi.
"""

import uuid
from typing import Any

from sqlalchemy import RowMapping, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.tables import users
from core.domain.users import User


def to_user(row: RowMapping) -> User:
    return User(
        id=row["id"],
        username=row["username"],
        password_hash=row["password_hash"],
        scopes=frozenset(row["scopes"]),
        token_version=row["token_version"],
    )


class SqlUserRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def get_by_username(self, username: str) -> User | None:
        return await self._one(users.c.username == username)

    async def get(self, user_id: uuid.UUID) -> User | None:
        return await self._one(users.c.id == user_id)

    async def update_password_hash(self, user_id: uuid.UUID, password_hash: str) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                update(users).where(users.c.id == user_id).values(password_hash=password_hash)
            )

    async def bump_token_version(self, user_id: uuid.UUID) -> int:
        async with self._engine.begin() as conn:
            result = await conn.execute(
                update(users)
                .where(users.c.id == user_id)
                .values(token_version=users.c.token_version + 1)
                .returning(users.c.token_version)
            )
            return int(result.scalar_one())

    async def upsert(self, *, username: str, password_hash: str, scopes: frozenset[str]) -> None:
        """Create the user, or replace password and scopes of the existing one."""
        statement = insert(users).values(
            id=uuid.uuid4(), username=username, password_hash=password_hash, scopes=sorted(scopes)
        )
        statement = statement.on_conflict_do_update(
            index_elements=[users.c.username],
            set_={
                "password_hash": statement.excluded.password_hash,
                "scopes": statement.excluded.scopes,
                # Đặt lại mật khẩu (có thể vì nghi lộ) thì mọi refresh token cũ phải chết.
                "token_version": users.c.token_version + 1,
            },
        )
        async with self._engine.begin() as conn:
            await conn.execute(statement)

    async def _one(self, condition: Any) -> User | None:
        async with self._engine.connect() as conn:
            row = (await conn.execute(select(users).where(condition))).mappings().first()
        return to_user(row) if row else None
