"""Shared parsing of OKX market-data rows: candles and instruments, in coin units."""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Final

from trading.domain.market import Candle, InstrumentRules

BAR: Final = "15m"
MS_PER_SECOND: Final = 1000
CLOSED: Final = "1"
# Chỉ số cột của dòng nến OKX: [ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm].
COL_CONFIRM: Final = 8


@dataclass(frozen=True, slots=True, kw_only=True)
class Instrument:
    """Exchange limits in coin plus `contract_value`, the coin one contract stands for."""

    rules: InstrumentRules
    contract_value: Decimal


def candle_from_row(symbol: str, row: list[str]) -> Candle:
    return Candle(
        symbol=symbol,
        open_at=datetime.fromtimestamp(int(row[0]) / MS_PER_SECOND, tz=UTC),
        open=Decimal(row[1]),
        high=Decimal(row[2]),
        low=Decimal(row[3]),
        close=Decimal(row[4]),
        # WATCH: cột volume là số contract, không phải coin; chiến lược không dùng nó.
        volume=Decimal(row[5]),
    )


def parse_instrument(symbol: str, item: dict[str, Any]) -> Instrument:
    """Tick size, quantity step, minimum quantity and max leverage of a SWAP, in coin units.

    OKX sizes orders in contracts; `ctVal` is the coin per contract (BTC 0.01, ETH 0.1), so the
    coin rules are the contract rules times `ctVal`. The only place this conversion lives.
    """
    contract_value = Decimal(item["ctVal"])
    rules = InstrumentRules(
        symbol=symbol,
        tick_size=Decimal(item["tickSz"]),
        qty_step=Decimal(item["lotSz"]) * contract_value,
        min_qty=Decimal(item["minSz"]) * contract_value,
        max_leverage=Decimal(item["lever"]),
    )
    return Instrument(rules=rules, contract_value=contract_value)
