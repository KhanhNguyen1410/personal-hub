"""`LoginAttempts` on Postgres."""

from datetime import datetime

from sqlalchemy import delete, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.audit import valid_ip
from core.adapters.db.tables import login_attempts
from core.domain.backoff import AttemptState, active_block, next_state


def _key(ip: str) -> str:
    # WATCH: không có bucket chung cho địa chỉ lạ; `client_ip` đã từ chối chúng ở ranh giới HTTP.
    canonical = valid_ip(ip)
    if canonical is None:
        raise ValueError(ip)
    return canonical


class SqlLoginAttempts:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def reserve(self, ip: str, *, now: datetime) -> datetime | None:
        key = _key(ip)
        async with self._engine.begin() as conn:
            # WATCH: một câu vừa tạo vừa khoá dòng. Cách cũ `INSERT ... DO NOTHING` rồi
            # `SELECT FOR UPDATE` có khe cho `clear` xoá dòng ở giữa → NoResultFound → 500.
            # Dòng mới có consecutive_failures = 0, coi như chưa có trạng thái.
            row = (
                (
                    await conn.execute(
                        insert(login_attempts)
                        .values(ip=key, consecutive_failures=0, last_failure_at=now)
                        .on_conflict_do_update(
                            index_elements=[login_attempts.c.ip],
                            set_={"ip": login_attempts.c.ip},
                        )
                        .returning(login_attempts)
                    )
                )
                .mappings()
                .one()
            )
            previous = _to_state(row) if row["consecutive_failures"] else None
            blocked_until = active_block(previous, now)
            if blocked_until is not None:
                return blocked_until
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
        return None

    async def clear(self, ip: str) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(delete(login_attempts).where(login_attempts.c.ip == _key(ip)))


def _to_state(row: object) -> AttemptState:
    return AttemptState(
        consecutive_failures=row["consecutive_failures"],  # type: ignore[index]
        last_failure_at=row["last_failure_at"],  # type: ignore[index]
        blocked_until=row["blocked_until"],  # type: ignore[index]
    )
