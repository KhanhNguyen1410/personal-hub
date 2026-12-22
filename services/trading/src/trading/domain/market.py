"""Market data and trading signals: plain values, no I/O."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


@dataclass(frozen=True, slots=True, kw_only=True)
class Candle:
    """One closed candle; `open_at` is when it opened (UTC)."""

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
class InstrumentRules:
    """Exchange limits of one contract, used by sizing to round orders."""

    symbol: str
    tick_size: Decimal
    qty_step: Decimal
    min_qty: Decimal
    max_leverage: Decimal
