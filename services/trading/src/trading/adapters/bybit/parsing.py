"""Shared parsing of Bybit market-data rows: candles and instruments (already in coin units)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Final

from trading.domain.market import Candle, InstrumentRules

CATEGORY: Final = "linear"
INTERVAL: Final = "15"
CANDLE_INTERVAL: Final = timedelta(minutes=15)
MS_PER_SECOND: Final = 1000


def to_ms(moment: datetime) -> int:
    return int(moment.timestamp() * MS_PER_SECOND)


def from_ms(value: str | int) -> datetime:
    return datetime.fromtimestamp(int(value) / MS_PER_SECOND, tz=UTC)


def candle_from_row(symbol: str, row: list[str]) -> Candle:
    """Row layout: [startTime ms, open, high, low, close, volume (coin), turnover]."""
    return Candle(
        symbol=symbol,
        open_at=from_ms(row[0]),
        open=Decimal(row[1]),
        high=Decimal(row[2]),
        low=Decimal(row[3]),
        close=Decimal(row[4]),
        volume=Decimal(row[5]),
    )


def is_closed(candle: Candle, length: timedelta, now: datetime) -> bool:
    # WATCH: Bybit trả cả nến đang chạy và không có cờ "đã đóng"; suy ra từ giờ mở + độ dài nến.
    return candle.open_at + length <= now


def parse_instrument(symbol: str, item: dict[str, Any]) -> InstrumentRules:
    """Linear contracts are sized in coin: `qtyStep` and `minOrderQty` need no conversion."""
    return InstrumentRules(
        symbol=symbol,
        tick_size=Decimal(item["priceFilter"]["tickSize"]),
        qty_step=Decimal(item["lotSizeFilter"]["qtyStep"]),
        min_qty=Decimal(item["lotSizeFilter"]["minOrderQty"]),
        max_leverage=Decimal(item["leverageFilter"]["maxLeverage"]),
    )
