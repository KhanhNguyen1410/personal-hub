"""`AuditLog` on Postgres: an append-only record of who did what from where."""

import ipaddress
from collections.abc import Mapping

from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.tables import audit_log
from core.application.ports import Clock
from hub_common.web import request_id_var


def valid_ip(candidate: str | None) -> str | None:
    """The address in canonical form, or None; a bad value must not make auditing fail."""
    if candidate is None:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


class SqlAuditLog:
    def __init__(self, engine: AsyncEngine, clock: Clock) -> None:
        self._engine = engine
        self._clock = clock

    async def record(
        self,
        action: str,
        *,
        actor: str | None,
        ip: str | None,
        details: Mapping[str, object] | None = None,
    ) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                insert(audit_log).values(
                    occurred_at=self._clock(),
                    action=action,
                    actor=actor,
                    ip=valid_ip(ip),
                    request_id=request_id_var.get(),
                    details=dict(details or {}),
                )
            )

    async def recent_successful_ips(self, actor: str, *, limit: int) -> list[str]:
        statement = (
            select(func.host(audit_log.c.ip))
            .where(
                audit_log.c.action == "login_succeeded",
                audit_log.c.actor == actor,
                audit_log.c.ip.is_not(None),
            )
            .order_by(audit_log.c.id.desc())
            .limit(limit)
        )
        async with self._engine.connect() as conn:
            return [row[0] for row in await conn.execute(statement)]
