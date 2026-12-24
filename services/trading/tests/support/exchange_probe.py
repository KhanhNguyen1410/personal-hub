"""A `FakeExchange` seen through the calls a use case makes, with failures on demand.

Wraps the fake instead of subclassing it (the fake is a slotted dataclass). It offers exactly the
methods `SyncExchange` and the kill-switch use cases need, and counts them so a test can say
"never resent": `calls["place_entry"] == 0`.
"""

from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from fake_exchange import FakeExchange

from trading.domain.errors import ExchangeUnavailable
from trading.domain.market import (
    AccountBalance,
    Candle,
    ClosedPnl,
    EntryOrder,
    InstrumentRules,
    PlacedOrder,
    Position,
)


@dataclass
class ExchangeProbe:
    inner: FakeExchange
    calls: Counter[str] = field(default_factory=Counter)
    log: list[str] = field(default_factory=list)
    fail_find: bool = False
    fail_cancel_all: bool = False
    fail_pnl: set[str] = field(default_factory=set)  # symbols whose close history errors
    closes: list[tuple[str, str]] = field(default_factory=list)  # (symbol, clOrdId)
    # Runs right after `cancel_all`: lets a test land an entry "late", as a real in-flight one can.
    # Runs inside `find_order` before it answers: lets a test move a trade "meanwhile", as its
    # own workflow would between the sweep's read and its write.
    on_find: Callable[[], Awaitable[None]] | None = None
    clock_at_positions: list[datetime] = field(default_factory=list)
    now: Callable[[], datetime] | None = None
    after_cancel_all: Callable[[], Awaitable[None]] | None = None
    # When set, `close_position` answers this order and leaves the position alone (a close the
    # exchange cancelled with nothing filled).
    close_answer: PlacedOrder | None = None

    async def positions(self) -> list[Position]:
        self.log.append("positions")
        if self.now is not None:
            self.clock_at_positions.append(self.now())
        self.calls["positions"] += 1
        return await self.inner.positions()

    async def held_symbols(self) -> set[str]:
        self.log.append("held_symbols")
        return await self.inner.held_symbols()

    async def equity(self) -> AccountBalance:
        self.log.append("equity")
        return await self.inner.equity()

    async def closed_pnl(self, symbol: str, *, since: datetime) -> list[ClosedPnl]:
        if symbol in self.fail_pnl:
            message = "exchange busy"
            raise ExchangeUnavailable(message)
        return await self.inner.closed_pnl(symbol, since=since)

    async def find_order(self, symbol: str, client_order_id: str) -> PlacedOrder | None:
        self.calls["find_order"] += 1
        if self.on_find is not None:
            await self.on_find()
        if self.fail_find:
            message = "exchange busy"
            raise ExchangeUnavailable(message)
        return await self.inner.find_order(symbol, client_order_id)

    async def close_position(self, symbol: str, client_order_id: str) -> PlacedOrder:
        self.calls["close_position"] += 1
        self.closes.append((symbol, client_order_id))
        if self.close_answer is not None:
            return self.close_answer
        return await self.inner.close_position(symbol, client_order_id)

    async def place_entry(self, order: EntryOrder) -> PlacedOrder:
        self.calls["place_entry"] += 1
        return await self.inner.place_entry(order)

    async def cancel_all(self) -> int:
        self.calls["cancel_all"] += 1
        if self.fail_cancel_all:
            message = "exchange busy"
            raise ExchangeUnavailable(message)
        cancelled = await self.inner.cancel_all()
        if self.after_cancel_all is not None:
            await self.after_cancel_all()
        return cancelled

    async def set_leverage(self, symbol: str, leverage: int) -> None:
        await self.inner.set_leverage(symbol, leverage)

    async def closed_candles(self, symbol: str, *, limit: int) -> list[Candle]:
        return await self.inner.closed_candles(symbol, limit=limit)

    async def last_price(self, symbol: str) -> Decimal:
        return await self.inner.last_price(symbol)

    async def instrument(self, symbol: str) -> InstrumentRules:
        return await self.inner.instrument(symbol)
