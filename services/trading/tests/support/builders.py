"""Builders for candles, so tests state only the numbers that matter."""

from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from trading.domain.market import Candle

SYMBOL = "BTCUSDT"
START = datetime(2026, 1, 1, tzinfo=UTC)
STEP = timedelta(minutes=15)
DEFAULT_SPREAD = Decimal("0.5")
DEFAULT_VOLUME = Decimal(10)


def candle(
    close: Decimal | str | int,
    *,
    index: int = 0,
    high: Decimal | str | int | None = None,
    low: Decimal | str | int | None = None,
) -> Candle:
    close_d = Decimal(close)
    return Candle(
        symbol=SYMBOL,
        open_at=START + STEP * index,
        open=close_d,
        high=close_d + DEFAULT_SPREAD if high is None else Decimal(high),
        low=close_d - DEFAULT_SPREAD if low is None else Decimal(low),
        close=close_d,
        volume=DEFAULT_VOLUME,
    )


def candles_from_closes(
    closes: Iterable[Decimal | str | int], *, symbol: str = SYMBOL
) -> list[Candle]:
    """Candles whose open equals close and whose range is close ± a fixed spread."""
    return [replace(candle(c, index=i), symbol=symbol) for i, c in enumerate(closes)]


def candles_from_rows(
    rows: Sequence[tuple[int | str, int | str, int | str]], *, symbol: str = SYMBOL
) -> list[Candle]:
    """Candles from `(high, low, close)` rows, one per 15 minutes."""
    return [
        replace(candle(close, index=i, high=high, low=low), symbol=symbol)
        for i, (high, low, close) in enumerate(rows)
    ]
