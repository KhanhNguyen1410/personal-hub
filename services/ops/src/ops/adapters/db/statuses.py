"""`StatusStore` on Postgres."""

from collections.abc import Sequence
from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from ops.adapters.db.tables import component_status
from ops.domain.health import ComponentStatus


class SqlStatuses:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def read(self) -> dict[str, ComponentStatus]:
        async with self._engine.connect() as conn:
            rows = (await conn.execute(select(component_status))).mappings()
            return {row["component"]: ComponentStatus(**row) for row in rows}

    async def save(self, statuses: Sequence[ComponentStatus]) -> None:
        if not statuses:
            return
        statement = insert(component_status).values([asdict(status) for status in statuses])
        new = statement.excluded
        async with self._engine.begin() as conn:
            await conn.execute(
                statement.on_conflict_do_update(
                    index_elements=[component_status.c.component],
                    set_={
                        "healthy": new.healthy,
                        "misses": new.misses,
                        "detail": new.detail,
                        "checked_at": new.checked_at,
                        "changed_at": new.changed_at,
                    },
                )
            )
