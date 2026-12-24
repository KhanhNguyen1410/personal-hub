"""What a contract test needs from one adapter under test."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Final

from trading.application.ports import Exchange
from trading.domain.market import EntryOrder, Side

SYMBOL: Final = "BTCUSDT"
ENTRY: Final = EntryOrder(
    symbol=SYMBOL,
    side=Side.BUY,
    qty=Decimal("0.01"),
    stop_loss=Decimal(96500),
    take_profit=Decimal(99400),
    client_order_id="hubtest0001",
)


@dataclass(frozen=True, slots=True, kw_only=True)
class Harness:
    exchange: Exchange
    entry: EntryOrder
    open_candle_at: datetime | None
    reject_next_order: Callable[[], Awaitable[str]]  # arranges the rejection, returns its code
