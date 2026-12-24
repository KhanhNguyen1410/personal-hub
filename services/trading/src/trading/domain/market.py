"""Market data and trading signals: plain values, no I/O."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final, Literal


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


class CandleInterval(StrEnum):
    """Candle lengths the Hub can chart; the value is Bybit's `interval` code (minutes)."""

    M1 = "1"
    M5 = "5"
    M15 = "15"
    H1 = "60"
    H4 = "240"

    @property
    def length(self) -> timedelta:
        return timedelta(minutes=int(self.value))


@dataclass(frozen=True, slots=True, kw_only=True)
class Candle:
    """One candle; `open_at` is when it opened (UTC).

    Closed, unless it came from `CandleReader.recent_candles`, whose last one is still forming.
    """

    symbol: str
    open_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


@dataclass(frozen=True, slots=True, kw_only=True)
class Signal:
    """A strategy's proposal; `entry` is the close of the signal candle."""

    symbol: str
    side: Side
    strategy: str
    candle_open_at: datetime
    entry: Decimal
    stop_loss: Decimal
    take_profit: Decimal


@dataclass(frozen=True, slots=True, kw_only=True)
class Quote:
    price: Decimal
    at: datetime | None  # the exchange's clock; None when its answer had no time


@dataclass(frozen=True, slots=True, kw_only=True)
class InstrumentRules:
    """Exchange limits of one contract, used by sizing to round orders."""

    symbol: str
    tick_size: Decimal
    qty_step: Decimal
    min_qty: Decimal
    max_leverage: Decimal


# Plan decision #14: the id we choose for an order, which is how we find it again after a timeout.
CLIENT_ORDER_ID_PATTERN: Final = re.compile(r"[A-Za-z0-9]{1,32}")

OrderStatus = Literal["new", "filled", "partially_filled", "cancelled", "rejected"]


def ensure_client_order_id(value: str) -> None:
    """Raise `ValueError` unless `value` is 1 to 32 ASCII letters or digits (`clOrdId`)."""
    if CLIENT_ORDER_ID_PATTERN.fullmatch(value) is None:
        msg = f"clOrdId must be 1-32 letters or digits, got {value!r}"
        raise ValueError(msg)


@dataclass(frozen=True, slots=True, kw_only=True)
class EntryOrder:
    """A market entry with its stop-loss and take-profit; `qty` is in coin."""

    symbol: str
    side: Side
    qty: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    client_order_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class PlacedOrder:
    client_order_id: str
    exchange_order_id: str | None
    status: OrderStatus
    filled_qty: Decimal
    avg_price: Decimal | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Position:
    """An open net position; `size` is in coin and always positive, `side` says long or short."""

    symbol: str
    side: Side
    size: Decimal
    entry_price: Decimal
    mark_price: Decimal
    stop_loss: Decimal | None
    take_profit: Decimal | None
    unrealized_pnl: Decimal


@dataclass(frozen=True, slots=True, kw_only=True)
class AccountBalance:
    """USDT equity and the part not locked as margin."""

    equity: Decimal
    available: Decimal


@dataclass(frozen=True, slots=True, kw_only=True)
class ClosedPnl:
    """One closed position; `pnl` is realised and already net of fees and funding."""

    symbol: str
    order_id: str
    closed_at: datetime
    qty: Decimal
    entry_price: Decimal
    exit_price: Decimal
    pnl: Decimal
