"""`PaperStore` on Postgres: the paper account's cash, orders and positions.

Every write is one transaction that locks the account row first, so entries, closes and settlements
from any process happen one after another.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Final

from sqlalchemy import Row, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from trading.adapters.db.tables import (
    SINGLETON_ID,
    paper_account,
    paper_leverage,
    paper_orders,
    paper_positions,
)
from trading.domain.errors import ExchangeRejected, ExchangeUnavailable, OrderOutcomeUnknown
from trading.domain.journal import plain
from trading.domain.market import ClosedPnl, EntryOrder, PlacedOrder, Side
from trading.domain.paper import (
    PaperAccount,
    PaperClose,
    PaperPosition,
    check_entry,
    filled_order,
    first_checked_minute,
)

# What a lost or refused database connection raises: SQLAlchemy's tree, or the driver's own.
DATABASE_ERRORS: Final = (SQLAlchemyError, OSError, TimeoutError)
ENTRY: Final = "entry"
CLOSE: Final = "close"
DUPLICATE_ID_CODE: Final = "duplicate_order_id"
# Before `set_leverage` was ever called: the most margin, so the least risk.
DEFAULT_LEVERAGE: Final = 1
_OPEN: Final = paper_positions.c.closed_at.is_(None)
_OPPOSITE: Final = {Side.BUY: Side.SELL, Side.SELL: Side.BUY}


class SqlPaperStore:
    def __init__(self, engine: AsyncEngine, *, starting_equity: Decimal) -> None:
        self._engine = engine
        self._starting_equity = starting_equity

    async def account(self) -> PaperAccount:
        async with self._reading() as conn:
            found = await _read_account(conn)
        if found is not None:
            return found
        async with self._writing():  # creates the row
            return self._new_account()

    def _new_account(self) -> PaperAccount:
        return PaperAccount(cash=self._starting_equity, positions=())

    async def set_leverage(self, symbol: str, leverage: int) -> None:
        async with self._writing() as conn:
            await conn.execute(
                pg_insert(paper_leverage)
                .values(symbol=symbol, leverage=leverage)
                .on_conflict_do_update(
                    index_elements=[paper_leverage.c.symbol], set_={"leverage": leverage}
                )
            )

    async def open_position(self, order: EntryOrder, *, fill: Decimal, at: datetime) -> PlacedOrder:
        async with self._writing() as conn:
            earlier = await _order(conn, order.client_order_id)
            if earlier is not None:
                if earlier.kind != ENTRY or earlier.symbol != order.symbol:
                    raise _duplicate(order.client_order_id)
                return _placed(earlier)
            account = await _read_account(conn) or self._new_account()
            leverage = await _leverage(conn, order.symbol)
            check_entry(account, order, fill=fill, leverage=leverage)
            await conn.execute(
                insert(paper_orders).values(
                    client_order_id=order.client_order_id,
                    symbol=order.symbol,
                    side=order.side.value,
                    kind=ENTRY,
                    qty=order.qty,
                    price=fill,
                    filled_at=at,
                )
            )
            await conn.execute(
                insert(paper_positions).values(
                    id=uuid.uuid4(),
                    symbol=order.symbol,
                    side=order.side.value,
                    qty=order.qty,
                    entry_price=fill,
                    stop_loss=order.stop_loss,
                    take_profit=order.take_profit,
                    leverage=leverage,
                    opened_at=at,
                    checked_until=first_checked_minute(at),
                )
            )
        return filled_order(order.client_order_id, order.qty, fill)

    async def mark_checked(self, position: PaperPosition, *, until: datetime) -> None:
        async with self._writing() as conn:
            await conn.execute(
                update(paper_positions)
                .where(
                    paper_positions.c.id == position.id,
                    _OPEN,
                    paper_positions.c.checked_until < until,
                )
                .values(checked_until=until)
            )

    async def close(
        self, position: PaperPosition, closing: PaperClose, *, client_order_id: str | None = None
    ) -> bool:
        async with self._writing() as conn:
            # WATCH: `closed_at IS NULL` trong WHERE là chốt "đóng một lần": ai đến sau cập nhật 0
            # dòng và không được đụng vào cash.
            closed = await conn.execute(
                update(paper_positions)
                .where(paper_positions.c.id == position.id, _OPEN)
                .values(
                    closed_at=closing.exit.at,
                    exit_price=closing.exit.price,
                    exit_reason=closing.exit.reason,
                    fees=closing.fees,
                    pnl=closing.pnl,
                )
            )
            if closed.rowcount == 0:
                return False
            await conn.execute(
                update(paper_account).values(cash=paper_account.c.cash + closing.pnl)
            )
            if client_order_id is not None:
                await self._record_close(conn, position, closing, client_order_id)
        return True

    @staticmethod
    async def _record_close(
        conn: AsyncConnection, position: PaperPosition, closing: PaperClose, client_order_id: str
    ) -> None:
        if await _order(conn, client_order_id) is not None:
            raise _duplicate(client_order_id)  # rolls the close back
        await conn.execute(
            insert(paper_orders).values(
                client_order_id=client_order_id,
                symbol=position.symbol,
                side=_OPPOSITE[position.side].value,
                kind=CLOSE,
                qty=position.qty,
                price=closing.exit.price,
                filled_at=closing.exit.at,
            )
        )

    async def find_order(self, symbol: str, client_order_id: str) -> PlacedOrder | None:
        async with self._reading() as conn:
            row = await _order(conn, client_order_id)
        return _placed(row) if row is not None and row.symbol == symbol else None

    async def closed_pnl(self, symbol: str, *, since: datetime) -> list[ClosedPnl]:
        statement = (
            select(paper_positions)
            .where(paper_positions.c.symbol == symbol, paper_positions.c.closed_at >= since)
            .order_by(paper_positions.c.closed_at)
        )
        async with self._reading() as conn:
            rows = (await conn.execute(statement)).all()
        return [_closed_pnl(row) for row in rows]

    # --- transactions --------------------------------------------------------------------------
    @asynccontextmanager
    async def _reading(self) -> AsyncIterator[AsyncConnection]:
        try:
            async with self._engine.connect() as conn:
                yield conn
        except DATABASE_ERRORS as err:
            raise _unavailable(err) from err

    @asynccontextmanager
    async def _writing(self) -> AsyncIterator[AsyncConnection]:
        """One transaction holding the account row, which it creates the first time.

        Raises:
            ExchangeUnavailable: the database failed before the commit; nothing was written.
            OrderOutcomeUnknown: it failed during the commit; look the order up.
        """
        committing = False
        try:
            async with self._engine.connect() as conn:
                await conn.execute(
                    pg_insert(paper_account)
                    .values(
                        id=SINGLETON_ID, cash=self._starting_equity, started_at=datetime.now(UTC)
                    )
                    .on_conflict_do_nothing()
                )
                await conn.execute(
                    select(paper_account.c.id)
                    .where(paper_account.c.id == SINGLETON_ID)
                    .with_for_update()
                )
                yield conn
                committing = True
                await conn.commit()
        except DATABASE_ERRORS as err:
            if committing:
                msg = f"paper account commit: {type(err).__name__}"
                raise OrderOutcomeUnknown(msg) from err
            raise _unavailable(err) from err


def _unavailable(err: Exception) -> ExchangeUnavailable:
    return ExchangeUnavailable(f"paper account: {type(err).__name__}")


def _duplicate(client_order_id: str) -> ExchangeRejected:
    return ExchangeRejected(
        f"order id {client_order_id} was used for another order", code=DUPLICATE_ID_CODE
    )


async def _read_account(conn: AsyncConnection) -> PaperAccount | None:
    # WATCH: tiền và vị thế đọc bằng MỘT câu lệnh. Hai câu thì một lần đóng chen vào giữa cho ra
    # equity thiếu cả lãi tạm tính lẫn PnL đã chốt, và số đó có thể thành mốc lỗ ngày.
    rows = (
        await conn.execute(
            select(paper_account.c.cash, paper_positions)
            .select_from(paper_account.outerjoin(paper_positions, _OPEN))
            .order_by(paper_positions.c.symbol)
        )
    ).all()
    if not rows:
        return None
    return PaperAccount(
        cash=_number(rows[0].cash), positions=tuple(_position(r) for r in rows if r.id is not None)
    )


async def _leverage(conn: AsyncConnection, symbol: str) -> int:
    found = await conn.scalar(
        select(paper_leverage.c.leverage).where(paper_leverage.c.symbol == symbol)
    )
    return DEFAULT_LEVERAGE if found is None else int(found)


async def _order(conn: AsyncConnection, client_order_id: str) -> Row[Any] | None:
    return (
        await conn.execute(
            select(paper_orders).where(paper_orders.c.client_order_id == client_order_id)
        )
    ).first()


def _number(value: Decimal) -> Decimal:
    """asyncpg reads `10000` as `Decimal('1E+4')`; messages and JSON want the plain form."""
    return Decimal(plain(value))


def _placed(row: Row[Any]) -> PlacedOrder:
    return filled_order(row.client_order_id, _number(row.qty), _number(row.price))


def _position(row: Row[Any]) -> PaperPosition:
    return PaperPosition(
        id=row.id,
        symbol=row.symbol,
        side=Side(row.side),
        qty=_number(row.qty),
        entry_price=_number(row.entry_price),
        stop_loss=_number(row.stop_loss),
        take_profit=_number(row.take_profit),
        leverage=row.leverage,
        opened_at=row.opened_at,
        checked_until=row.checked_until,
    )


def _closed_pnl(row: Row[Any]) -> ClosedPnl:
    return ClosedPnl(
        symbol=row.symbol,
        order_id=f"paper-{row.id}",
        closed_at=row.closed_at,
        qty=_number(row.qty),
        entry_price=_number(row.entry_price),
        exit_price=_number(row.exit_price),
        pnl=_number(row.pnl),
    )
