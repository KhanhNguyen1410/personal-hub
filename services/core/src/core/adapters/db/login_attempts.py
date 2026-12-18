"""`LoginAttempts` on Postgres."""

from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.audit import valid_ip
from core.adapters.db.tables import login_attempts
from core.domain.backoff import AttemptState, next_state

# Addresses we cannot parse (should not happen behind Traefik) share one bucket instead of
# crashing the login; a fixed documentation-range address keeps the column a valid `inet`.
UNKNOWN_IP = "0.0.0.0"


def _key(ip: str) -> str:
    return valid_ip(ip) or UNKNOWN_IP


class SqlLoginAttempts:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def get(self, ip: str) -> AttemptState | None:
        async with self._engine.connect() as conn:
            row = (
                (await conn.execute(select(login_attempts).where(login_attempts.c.ip == _key(ip))))
                .mappings()
                .first()
            )
        return _to_state(row) if row else None

    async def record_failure(self, ip: str, *, now: datetime) -> AttemptState:
        key = _key(ip)
        async with self._engine.begin() as conn:
            # Make sure the row exists, then lock it: concurrent failures queue up here, so each
            # one reads the count the previous one wrote and none is lost.
            await conn.execute(
                insert(login_attempts)
                .values(ip=key, consecutive_failures=0, last_failure_at=now)
                .on_conflict_do_nothing(index_elements=[login_attempts.c.ip])
            )
            row = (
                (
                    await conn.execute(
                        select(login_attempts).where(login_attempts.c.ip == key).with_for_update()
                    )
                )
                .mappings()
                .one()
            )
            previous = _to_state(row) if row["consecutive_failures"] else None
            state = next_state(previous, now)
            await conn.execute(
                update(login_attempts)
                .where(login_attempts.c.ip == key)
                .values(
                    consecutive_failures=state.consecutive_failures,
                    last_failure_at=state.last_failure_at,
                    blocked_until=state.blocked_until,
                )
            )
        return state

    async def clear(self, ip: str) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(delete(login_attempts).where(login_attempts.c.ip == _key(ip)))


def _to_state(row: object) -> AttemptState:
    return AttemptState(
        consecutive_failures=row["consecutive_failures"],  # type: ignore[index]
        last_failure_at=row["last_failure_at"],  # type: ignore[index]
        blocked_until=row["blocked_until"],  # type: ignore[index]
    )
