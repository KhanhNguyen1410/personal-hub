"""What a contract test needs from one adapter under test."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from trading.application.ports import Exchange
from trading.domain.market import EntryOrder


@dataclass(frozen=True, slots=True, kw_only=True)
class Harness:
    exchange: Exchange
    entry: EntryOrder
    open_candle_at: datetime | None
    reject_next_order: Callable[[], str]  # arranges the rejection and returns its error code
