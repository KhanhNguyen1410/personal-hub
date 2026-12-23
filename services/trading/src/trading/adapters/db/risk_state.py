"""`RiskStateStore` on Postgres: the day's start equity and the kill switch's halted flag."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from trading.adapters.db.tables import SINGLETON_ID, account_snapshot, halt_state, risk_days, trades
from trading.adapters.db.trades import count_trades_on
from trading.domain.errors import (
    NoSnapshotAfterHalt,
    NotHalted,
    PositionsStillOpen,
    TradesStillLive,
)
from trading.domain.journal import ORDER_IN_FLIGHT_STATUSES, HaltState
from trading.domain.risk import RiskContext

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
        async with self._engine.begin() as conn:
            await self._fix_day_start(conn, day, equity)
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

    async def record_day_start(self, *, day: date, equity: Decimal) -> None:
        async with self._engine.begin() as conn:
            await self._fix_day_start(conn, day, equity)

    @staticmethod
    async def _fix_day_start(conn: AsyncConnection, day: date, equity: Decimal) -> None:
        # LEARN: ON CONFLICT DO NOTHING làm "lần đầu trong ngày" an toàn khi hai tiến trình cùng
        # hỏi: chỉ một bên ghi được, bên kia đọc lại giá trị của bên thắng.
        await conn.execute(
            pg_insert(risk_days)
            .values(day=day, start_equity=equity)
            .on_conflict_do_nothing(index_elements=[risk_days.c.day])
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
            # WATCH: ở nhánh UPDATE, `halted_at` = GREATEST(now, released_at) trên bản ghi đã khoá:
            # halt phải đợi release thì `now` đọc trước khi đợi có thể sớm hơn lúc release commit,
            # và một snapshot sạch cũ sẽ qua điều kiện "sau halt". NULL bị GREATEST bỏ qua.
            "halted_at": now,
            "halted_by": by,
            "released_at": None,
        }
        statement = (
            pg_insert(halt_state)
            .values(id=SINGLETON_ID, **values)
            .on_conflict_do_update(
                index_elements=[halt_state.c.id],
                set_={**values, "halted_at": func.greatest(now, halt_state.c.released_at)},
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
        # WATCH: một giao dịch, khoá dòng `halt_state` trước. Một `halt()` đến giữa chừng phải xếp
        # hàng sau (nó đánh giá lại `WHERE halted = false` trên bản ghi mới, nên halt không mất);
        # snapshot bị `FOR SHARE` để sync không chen một vị thế vào giữa kiểm tra và mở khoá.
        async with self._engine.begin() as conn:
            state = (
                await conn.execute(
                    select(halt_state).where(halt_state.c.id == SINGLETON_ID).with_for_update()
                )
            ).first()
            if state is None or not state.halted:
                message = "the kill switch is not on"
                raise NotHalted(message)
            await self._check_clean(conn, state.halted_at)
            await conn.execute(
                update(halt_state)
                .where(halt_state.c.id == SINGLETON_ID)
                .values(halted=False, released_at=now)
            )

    @staticmethod
    async def _check_clean(conn: AsyncConnection, halted_at: datetime) -> None:
        """Raise the first unmet release condition (Khánh, 22/12/2026), in this order."""
        snapshot = (
            await conn.execute(
                select(account_snapshot.c.taken_at, account_snapshot.c.positions)
                .where(account_snapshot.c.id == SINGLETON_ID)
                .with_for_update(read=True)
            )
        ).first()
        if snapshot is None or snapshot.taken_at <= halted_at:
            message = f"{NoSnapshotAfterHalt.code}: no account sync since the halt at {halted_at}"
            raise NoSnapshotAfterHalt(message)
        if snapshot.positions:
            message = f"{PositionsStillOpen.code}: {len(snapshot.positions)} position(s) open"
            raise PositionsStillOpen(message)
        live = await conn.scalar(
            select(func.count()).where(
                trades.c.status.in_([s.value for s in ORDER_IN_FLIGHT_STATUSES])
            )
        )
        if live:
            message = f"{TradesStillLive.code}: {live} trade(s) in placing, open or unknown"
            raise TradesStillLive(message)

    async def is_halted(self) -> bool:
        return (await self.halt_state()).halted

    async def halt_state(self) -> HaltState:
        async with self._engine.connect() as conn:
            row = (
                await conn.execute(select(halt_state).where(halt_state.c.id == SINGLETON_ID))
            ).first()
        return NOT_HALTED if row is None else _to_state(row)
