"""Ports to the exchange, split by what a caller needs (interface segregation, spec §10.6).

JAVA≈: ba interface nhỏ thay vì một `ExchangeService` to; `typing.Protocol` là structural typing,
adapter không cần `implements`.
"""

from datetime import datetime
from decimal import Decimal
from typing import Protocol

from trading.domain.market import (
    AccountBalance,
    Candle,
    ClosedPnl,
    EntryOrder,
    InstrumentRules,
    PlacedOrder,
    Position,
)


class MarketDataReader(Protocol):
    async def closed_candles(self, symbol: str, *, limit: int) -> list[Candle]:
        """Closed 15m candles, oldest first; the candle still forming is never included."""
        ...

    async def last_price(self, symbol: str) -> Decimal: ...

    async def instrument(self, symbol: str) -> InstrumentRules:
        """Exchange limits in coin units."""
        ...


class OrderPlacer(Protocol):
    async def set_leverage(self, symbol: str, leverage: int) -> None:
        """Setting the level it already has is not an error."""
        ...

    async def place_entry(self, order: EntryOrder) -> PlacedOrder:
        """Raises `OrderOutcomeUnknown` when the order may or may not have landed; never resend."""
        ...

    async def close_position(self, symbol: str, client_order_id: str) -> PlacedOrder:
        """Close the whole position at market and cancel its attached TP/SL."""
        ...

    async def find_order(self, symbol: str, client_order_id: str) -> PlacedOrder | None:
        """Look in open and historical orders; `None` means the exchange has no such order."""
        ...

    async def cancel_all(self) -> int:
        """Cancel every pending and conditional order; returns how many were cancelled."""
        ...


class PositionReader(Protocol):
    async def positions(self) -> list[Position]: ...

    async def equity(self) -> AccountBalance: ...

    async def closed_pnl(self, symbol: str, *, since: datetime) -> list[ClosedPnl]: ...


class Exchange(MarketDataReader, OrderPlacer, PositionReader, Protocol):
    """All three; the adapters implement this, use cases ask only for the part they use."""
