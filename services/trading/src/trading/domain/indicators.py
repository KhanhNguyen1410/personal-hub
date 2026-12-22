"""Wilder indicators on Decimal. Entries without enough history are `None`."""

from collections.abc import Sequence
from decimal import Decimal
from itertools import pairwise

from trading.domain.market import Candle

DEFAULT_PERIOD = 14
RSI_MAX = Decimal(100)
RSI_NEUTRAL = Decimal(50)
EMA_NUMERATOR = Decimal(2)


def rsi(closes: Sequence[Decimal], period: int = DEFAULT_PERIOD) -> list[Decimal | None]:
    """Wilder RSI; the first value sits at index `period`.

    Average gain and loss are seeded with a plain mean of the first `period` changes, then smoothed
    as (previous * (period - 1) + current) / period.
    """
    result: list[Decimal | None] = [None] * len(closes)
    if len(closes) <= period:
        return result
    changes = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    avg_gain = sum((c for c in changes[:period] if c > 0), Decimal(0)) / period
    avg_loss = sum((-c for c in changes[:period] if c < 0), Decimal(0)) / period
    result[period] = _rsi_value(avg_gain, avg_loss)
    for i in range(period, len(changes)):
        gain = max(changes[i], Decimal(0))
        loss = max(-changes[i], Decimal(0))
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        result[i + 1] = _rsi_value(avg_gain, avg_loss)
    return result


def _rsi_value(avg_gain: Decimal, avg_loss: Decimal) -> Decimal:
    total = avg_gain + avg_loss
    if total == 0:
        return RSI_NEUTRAL  # flat series: neither side wins
    return RSI_MAX * avg_gain / total  # = 100 - 100 / (1 + gain/loss), and 100 when loss = 0


def ema(values: Sequence[Decimal], period: int) -> list[Decimal | None]:
    """EMA seeded with the SMA of the first `period` values (first value at index `period - 1`)."""
    result: list[Decimal | None] = [None] * len(values)
    if len(values) < period:
        return result
    alpha = EMA_NUMERATOR / (period + 1)
    current = sum(values[:period], Decimal(0)) / period
    result[period - 1] = current
    for i in range(period, len(values)):
        current += (values[i] - current) * alpha
        result[i] = current
    return result


def true_ranges(candles: Sequence[Candle]) -> list[Decimal]:
    """True range per candle; the first has no previous close, so it is high - low."""
    ranges = [candles[0].high - candles[0].low] if candles else []
    for previous, current in pairwise(candles):
        ranges.append(
            max(
                current.high - current.low,
                abs(current.high - previous.close),
                abs(current.low - previous.close),
            )
        )
    return ranges


def atr(candles: Sequence[Candle], period: int = DEFAULT_PERIOD) -> list[Decimal | None]:
    """Wilder ATR; seeded at index `period` with the mean of true ranges 1..period."""
    result: list[Decimal | None] = [None] * len(candles)
    if len(candles) <= period:
        return result
    ranges = true_ranges(candles)
    current = sum(ranges[1 : period + 1], Decimal(0)) / period
    result[period] = current
    for i in range(period + 1, len(candles)):
        current = (current * (period - 1) + ranges[i]) / period
        result[i] = current
    return result
