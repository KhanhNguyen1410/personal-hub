"""In-memory `Exchange` for tests: fills market orders at the last price, no fees, no slippage.

It obeys the same contract as `BybitExchange` (tests/contract), plus knobs to stage failures that
are hard to produce on a real exchange. Unlike Bybit it refuses a second entry on the same symbol,
because the journal allows only one live trade per symbol.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Final

from trading.domain.errors import (
    NO_POSITION_CODE,
    ExchangeError,
    ExchangeRejected,
    ExchangeUnavailable,
    OrderOutcomeUnknown,
)
from trading.domain.market import (
    AccountBalance,
    Candle,
    CandleInterval,
    ClosedPnl,
    EntryOrder,
    InstrumentRules,
    OrderStatus,
    PlacedOrder,
    Position,
    Quote,
    Side,
    ensure_client_order_id,
)

DEFAULT_RULES: Final = {
    "BTCUSDT": InstrumentRules(
        symbol="BTCUSDT",
        tick_size=Decimal("0.1"),
        qty_step=Decimal("0.0001"),
        min_qty=Decimal("0.0001"),
        max_leverage=Decimal(100),
    ),
    "ETHUSDT": InstrumentRules(
        symbol="ETHUSDT",
        tick_size=Decimal("0.01"),
        qty_step=Decimal("0.1"),
        min_qty=Decimal("0.1"),
        max_leverage=Decimal(100),
    ),
}
START_EQUITY: Final = Decimal(10000)
MINUTE: Final = timedelta(minutes=1)


@dataclass(slots=True)
class _Staged:
    error: type[ExchangeError]
    after_accept: bool
    code: str


@dataclass(slots=True)
class FakeExchange:
    cash: Decimal = START_EQUITY
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    prices: dict[str, Decimal] = field(default_factory=dict)
    leverage: dict[str, int] = field(default_factory=dict)
    # Pairs whose price source is down.
    market_down: set[str] = field(default_factory=set)
    _closed: dict[str, list[Candle]] = field(default_factory=dict)
    _minutes: dict[str, list[Candle]] = field(default_factory=dict)
    _positions: dict[str, Position] = field(default_factory=dict)
    _orders: dict[str, PlacedOrder] = field(default_factory=dict)
    _pnl: list[ClosedPnl] = field(default_factory=list)
    _staged: _Staged | None = None
    _drop_stop: bool = False
    _resting: int = 0
    _answer_status: OrderStatus | None = None
    _open_candle: Candle | None = None

    # --- knobs for tests -------------------------------------------------------------------
    def seed_candles(
        self, symbol: str, *, closed: list[Candle], open_candle: Candle | None = None
    ) -> None:
        self._closed[symbol] = list(closed)
        self._open_candle = open_candle

    def seed_minutes(self, symbol: str, candles: list[Candle]) -> None:
        """The 1m candles of `symbol`; one not yet closed on `clock` is the forming one."""
        self._minutes[symbol] = sorted(candles, key=lambda c: c.open_at)

    def set_price(self, symbol: str, price: Decimal) -> None:
        self.prices[symbol] = price

    def fail_next_place(
        self,
        *,
        with_: type[ExchangeError] = OrderOutcomeUnknown,
        after_accept: bool = False,
        code: str = "",
    ) -> None:
        """Make the next `place_entry`/`close_position` raise; `after_accept` fills it first."""
        self._staged = _Staged(with_, after_accept, code)

    def answer_next_place_with_status(self, status: OrderStatus) -> None:
        """The next entry is answered with `status`, nothing filled and no position opened."""
        self._answer_status = status

    def drop_stop_loss_on_next_fill(self) -> None:
        self._drop_stop = True

    def rest_orders(self, count: int) -> None:
        """Entry or conditional orders waiting in the book (not a position's own TP/SL)."""
        self._resting = count

    def book_pnl(self, record: ClosedPnl) -> None:
        """A close record the exchange published, whatever the positions say."""
        self._pnl.append(record)

    def hit_stop(self, symbol: str) -> None:
        """Price reaches the stop-loss: the position closes there and the loss is booked."""
        position = self._positions[symbol]
        if position.stop_loss is None:
            msg = f"{symbol} has no stop-loss to hit"
            raise ValueError(msg)
        self.prices[symbol] = position.stop_loss
        self._book_close(position, position.stop_loss)

    # --- MarketDataReader ------------------------------------------------------------------
    async def closed_candles(self, symbol: str, *, limit: int) -> list[Candle]:
        return self._closed.get(symbol, [])[-limit:]

    async def last_price(self, symbol: str) -> Decimal:
        self._require_market(symbol)
        return self.prices[symbol]

    async def quote(self, symbol: str) -> Quote:
        return Quote(price=await self.last_price(symbol), at=self.clock())

    async def instrument(self, symbol: str) -> InstrumentRules:
        return DEFAULT_RULES[symbol]

    # --- CandleReader ----------------------------------------------------------------------
    async def candles_since(self, symbol: str, *, since: datetime) -> list[Candle]:
        self._require_market(symbol)
        now = self.clock()
        found = [
            c
            for c in self._minutes.get(symbol, [])
            if c.open_at >= since and c.open_at + MINUTE <= now
        ]
        for before, after in pairwise(found):
            if after.open_at - before.open_at != MINUTE:
                msg = f"{symbol}: a 1m candle is missing"
                raise ExchangeUnavailable(msg)
        return found

    async def recent_candles(
        self, symbol: str, interval: CandleInterval, *, limit: int
    ) -> list[Candle]:
        self._require_market(symbol)
        source = self._minutes if interval is CandleInterval.M1 else self._closed
        return source.get(symbol, [])[-limit:]

    # --- OrderPlacer -----------------------------------------------------------------------
    async def set_leverage(self, symbol: str, leverage: int) -> None:
        self.leverage[symbol] = leverage

    async def place_entry(self, order: EntryOrder) -> PlacedOrder:
        ensure_client_order_id(order.client_order_id)
        staged, self._staged = self._staged, None
        if staged is not None and not staged.after_accept:
            raise _raise(staged)
        answer, self._answer_status = self._answer_status, None
        if answer is not None:
            dead = PlacedOrder(
                client_order_id=order.client_order_id,
                exchange_order_id=f"fake-{order.client_order_id}",
                status=answer,
                filled_qty=Decimal(0),
                avg_price=None,
            )
            self._orders[order.client_order_id] = dead
            return dead
        if order.symbol in self._positions:
            msg = f"{order.symbol} already has a position"
            raise ExchangeRejected(msg, code="51000")
        placed = self._fill_entry(order)
        if staged is not None:
            raise _raise(staged)
        return placed

    async def close_position(self, symbol: str, client_order_id: str) -> PlacedOrder:
        ensure_client_order_id(client_order_id)
        staged, self._staged = self._staged, None
        if staged is not None and not staged.after_accept:
            raise _raise(staged)
        position = self._positions.get(symbol)
        if position is None:
            msg = "position does not exist"
            raise ExchangeRejected(msg, code=NO_POSITION_CODE)
        price = self.prices[symbol]
        self._book_close(position, price)
        placed = _filled(client_order_id, position.size, price)
        self._orders[client_order_id] = placed
        if staged is not None:
            raise _raise(staged)
        return placed

    async def find_order(
        self,
        symbol: str,  # noqa: ARG002 - the port passes it; ids are unique in the fake
        client_order_id: str,
    ) -> PlacedOrder | None:
        return self._orders.get(client_order_id)

    async def cancel_all(self) -> int:
        cancelled, self._resting = self._resting, 0  # a position keeps its own TP/SL (C8)
        return cancelled

    # --- PositionReader --------------------------------------------------------------------
    async def positions(self) -> list[Position]:
        return [self._marked(p) for p in self._positions.values()]

    async def held_symbols(self) -> set[str]:
        return set(self._positions)

    async def equity(self) -> AccountBalance:
        unrealized = sum((p.unrealized_pnl for p in await self.positions()), Decimal(0))
        return AccountBalance(equity=self.cash + unrealized, available=self.cash)

    async def closed_pnl(self, symbol: str, *, since: datetime) -> list[ClosedPnl]:
        return [p for p in self._pnl if p.symbol == symbol and p.closed_at >= since]

    # --- internals -------------------------------------------------------------------------
    def _require_market(self, symbol: str) -> None:
        if symbol in self.market_down:
            msg = "staged price outage"
            raise ExchangeUnavailable(msg)

    def _fill_entry(self, order: EntryOrder) -> PlacedOrder:
        price = self.prices[order.symbol]
        dropped, self._drop_stop = self._drop_stop, False
        self._positions[order.symbol] = Position(
            symbol=order.symbol,
            side=order.side,
            size=order.qty,
            entry_price=price,
            mark_price=price,
            stop_loss=None if dropped else order.stop_loss,
            take_profit=None if dropped else order.take_profit,
            unrealized_pnl=Decimal(0),
        )
        placed = _filled(order.client_order_id, order.qty, price)
        self._orders[order.client_order_id] = placed
        return placed

    def _marked(self, position: Position) -> Position:
        mark = self.prices[position.symbol]
        sign = 1 if position.side is Side.BUY else -1
        pnl = (mark - position.entry_price) * position.size * sign
        return replace(position, mark_price=mark, unrealized_pnl=pnl)

    def _book_close(self, position: Position, price: Decimal) -> None:
        sign = 1 if position.side is Side.BUY else -1
        pnl = (price - position.entry_price) * position.size * sign
        self.cash += pnl
        del self._positions[position.symbol]
        self._pnl.append(
            ClosedPnl(
                symbol=position.symbol,
                order_id=f"fake-{len(self._pnl) + 1}",
                closed_at=self.clock(),
                qty=position.size,
                entry_price=position.entry_price,
                exit_price=price,
                pnl=pnl,
            )
        )


def _filled(client_order_id: str, qty: Decimal, price: Decimal) -> PlacedOrder:
    return PlacedOrder(
        client_order_id=client_order_id,
        exchange_order_id=f"fake-{client_order_id}",
        status="filled",
        filled_qty=qty,
        avg_price=price,
    )


def _raise(staged: _Staged) -> ExchangeError:
    return staged.error("staged failure", code=staged.code)
