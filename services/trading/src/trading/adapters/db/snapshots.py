"""`SnapshotStore` on Postgres: one row, overwritten by every sync."""

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncEngine

from trading.adapters.db.tables import SINGLETON_ID, account_snapshot
from trading.domain.journal import AccountSnapshot, plain
from trading.domain.market import Position, Side


def _optional(value: Decimal | None) -> str | None:
    return None if value is None else plain(value)


def _position_json(position: Position) -> dict[str, Any]:
    # WATCH: jsonb không có Decimal; lưu chuỗi để không qua float (jsonb number là float ở nhiều
    # client). Đọc về bằng Decimal(str).
    return {
        "symbol": position.symbol,
        "side": position.side.value,
        "size": plain(position.size),
        "entry_price": plain(position.entry_price),
        "mark_price": plain(position.mark_price),
        "stop_loss": _optional(position.stop_loss),
        "take_profit": _optional(position.take_profit),
        "unrealized_pnl": plain(position.unrealized_pnl),
    }


def _decimal(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


def _position(raw: dict[str, Any]) -> Position:
    return Position(
        symbol=raw["symbol"],
        side=Side(raw["side"]),
        size=Decimal(raw["size"]),
        entry_price=Decimal(raw["entry_price"]),
        mark_price=Decimal(raw["mark_price"]),
        stop_loss=_decimal(raw["stop_loss"]),
        take_profit=_decimal(raw["take_profit"]),
        unrealized_pnl=Decimal(raw["unrealized_pnl"]),
    )


class SqlSnapshotStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def save(self, snapshot: AccountSnapshot) -> None:
        values = {
            "taken_at": snapshot.taken_at,
            "equity": snapshot.equity,
            "available": snapshot.available,
            "positions": [_position_json(p) for p in snapshot.positions],
        }
        statement = (
            pg_insert(account_snapshot)
            .values(id=SINGLETON_ID, **values)
            .on_conflict_do_update(
                index_elements=[account_snapshot.c.id],
                set_=values,
                # WATCH: một sync chậm commit muộn không được đè snapshot mới hơn của sync sau.
                where=account_snapshot.c.taken_at <= snapshot.taken_at,
            )
        )
        async with self._engine.begin() as conn:
            await conn.execute(statement)

    async def latest(self) -> AccountSnapshot | None:
        async with self._engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        select(account_snapshot).where(account_snapshot.c.id == SINGLETON_ID)
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return AccountSnapshot(
            taken_at=row["taken_at"],
            equity=row["equity"],
            available=row["available"],
            positions=tuple(_position(p) for p in row["positions"]),
        )
