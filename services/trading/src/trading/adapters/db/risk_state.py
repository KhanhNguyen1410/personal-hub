"""`RiskStateStore` on Postgres: the day's start equity and the kill switch's halted flag."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncEngine

from trading.adapters.db.tables import halt_state, risk_days
from trading.adapters.db.trades import count_trades_on
from trading.domain.errors import NotHalted
from trading.domain.journal import HaltState
from trading.domain.risk import RiskContext

SINGLETON_ID = 1
NOT_HALTED = HaltState(halted=False, halt_id=None, halted_at=None, halted_by=None, released_at=None)


def _to_state(row: object) -> HaltState:
    mapping = row._mapping  # type: ignore[attr-defined]
    return HaltState(
        halted=mapping["halted"],
        halt_id=mapping["halt_id"],
        halted_at=mapping["halted_at"],
        halted_by=mapping["halted_by"],
        released_at=mapping["released_at"],
    )


class SqlRiskStateStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def context(
        self, *, equity: Decimal, day: date, open_symbols: frozenset[str]
    ) -> RiskContext:
        # LEARN: ON CONFLICT DO NOTHING làm "lần đầu trong ngày" an toàn khi hai tiến trình cùng
        # hỏi: chỉ một bên ghi được, bên kia đọc lại giá trị của bên thắng.
        async with self._engine.begin() as conn:
            await conn.execute(
                pg_insert(risk_days)
                .values(day=day, start_equity=equity)
                .on_conflict_do_nothing(index_elements=[risk_days.c.day])
            )
            start = (
                await conn.execute(select(risk_days.c.start_equity).where(risk_days.c.day == day))
            ).scalar_one()
            halted = await conn.scalar(
                select(halt_state.c.halted).where(halt_state.c.id == SINGLETON_ID)
            )
            trades_today = await count_trades_on(conn, day)
        return RiskContext(
            equity=equity,
            day_start_equity=Decimal(str(start)),
            trades_today=trades_today,
            open_symbols=open_symbols,
            halted=bool(halted),
        )

    async def day_start_equity(self, day: date) -> Decimal | None:
        async with self._engine.connect() as conn:
            return await conn.scalar(select(risk_days.c.start_equity).where(risk_days.c.day == day))

    async def halt(self, *, by: str, now: datetime) -> HaltState:
        # WATCH: một câu upsert có điều kiện `WHERE halted = false`: đã halted thì không đụng gì
        # và halt_id cũ được giữ, nên gọi lại không tạo workflow thứ hai.
        values = {
            "halted": True,
            "halt_id": uuid.uuid4(),
            "halted_at": now,
            "halted_by": by,
            "released_at": None,
        }
        statement = (
            pg_insert(halt_state)
            .values(id=SINGLETON_ID, **values)
            .on_conflict_do_update(
                index_elements=[halt_state.c.id],
                set_=values,
                where=halt_state.c.halted.is_(False),
            )
            .returning(halt_state)
        )
        async with self._engine.begin() as conn:
            row = (await conn.execute(statement)).first()
            if row is None:
                row = (
                    await conn.execute(select(halt_state).where(halt_state.c.id == SINGLETON_ID))
                ).one()
        return _to_state(row)

    async def release(self, *, now: datetime) -> None:
        async with self._engine.begin() as conn:
            released = await conn.scalar(
                update(halt_state)
                .where(halt_state.c.id == SINGLETON_ID, halt_state.c.halted.is_(True))
                .values(halted=False, released_at=now)
                .returning(halt_state.c.id)
            )
        if released is None:
            message = "the kill switch is not on"
            raise NotHalted(message)

    async def is_halted(self) -> bool:
        return (await self.halt_state()).halted

    async def halt_state(self) -> HaltState:
        async with self._engine.connect() as conn:
            row = (
                await conn.execute(select(halt_state).where(halt_state.c.id == SINGLETON_ID))
            ).first()
        return NOT_HALTED if row is None else _to_state(row)
