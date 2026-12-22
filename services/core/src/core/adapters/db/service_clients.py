"""`ServiceClientRepository` on Postgres."""

from sqlalchemy import RowMapping, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.tables import service_clients
from core.domain.clients import ServiceClient


def to_client(row: RowMapping) -> ServiceClient:
    return ServiceClient(
        client_id=row["client_id"],
        secret_hash=row["secret_hash"],
        allowed_scopes=frozenset(row["allowed_scopes"]),
        disabled=row["disabled_at"] is not None,
    )


class SqlServiceClientRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def get(self, client_id: str) -> ServiceClient | None:
        statement = select(service_clients).where(service_clients.c.client_id == client_id)
        async with self._engine.connect() as conn:
            row = (await conn.execute(statement)).mappings().first()
        return to_client(row) if row else None

    async def upsert(self, *, client_id: str, secret_hash: str, scopes: frozenset[str]) -> None:
        """Create the client, or replace secret and scopes of the existing one.

        WATCH: không đụng `disabled_at`: seed lại không được tự bật một client đã bị tắt.
        """
        statement = insert(service_clients).values(
            client_id=client_id, secret_hash=secret_hash, allowed_scopes=sorted(scopes)
        )
        statement = statement.on_conflict_do_update(
            index_elements=[service_clients.c.client_id],
            set_={
                "secret_hash": statement.excluded.secret_hash,
                "allowed_scopes": statement.excluded.allowed_scopes,
            },
        )
        async with self._engine.begin() as conn:
            await conn.execute(statement)
