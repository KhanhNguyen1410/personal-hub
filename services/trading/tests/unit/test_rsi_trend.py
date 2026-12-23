"""rsi_trend: RSI(14) crossing 30/70 in the direction of the EMA200 trend."""

from decimal import Decimal

from builders import candles_from_closes

from trading.domain.indicators import atr, ema, rsi
from trading.domain.market import Candle, Side
from trading.domain.strategies import RsiTrend

STRATEGY = RsiTrend()
TREND_LENGTH = 240
PULLBACK = 20


def _uptrend_pullback_rebound() -> list[Candle]:
    closes = [Decimal(100 + i) for i in range(TREND_LENGTH)]
    top = closes[-1]
    closes += [top - i for i in range(1, PULLBACK + 1)]
    closes += [closes[-1] + 3 * i for i in range(1, 10)]
    return candles_from_closes(closes)


def _downtrend_rally_drop() -> list[Candle]:
    closes = [Decimal(1000 - i) for i in range(TREND_LENGTH)]
    bottom = closes[-1]
    closes += [bottom + i for i in range(1, PULLBACK + 1)]
    closes += [closes[-1] - 3 * i for i in range(1, 10)]
    return candles_from_closes(closes)


def _cross_indices(candles: list[Candle], *, up: bool) -> list[int]:
    values = rsi([c.close for c in candles])
    found = []
    for i in range(1, len(values)):
        prev, now = values[i - 1], values[i]
        if prev is None or now is None:
            continue
        if (up and prev < 30 <= now) or (not up and prev > 70 >= now):
            found.append(i)
    return found


def test_rsi_trend_goes_long_when_rsi_crosses_up_30_above_ema200() -> None:
    candles = _uptrend_pullback_rebound()
    (cross,) = _cross_indices(candles, up=True)

    signal = STRATEGY.evaluate(candles[: cross + 1])

    assert signal is not None
    window = candles[: cross + 1][-STRATEGY.required_candles :]
    entry = window[-1].close
    atr_now = atr(window)[-1]
    assert atr_now is not None
    assert signal.side is Side.BUY
    assert signal.strategy == "rsi_trend"
    assert signal.symbol == "BTCUSDT"
    assert signal.candle_open_at == window[-1].open_at
    assert signal.entry == entry
    assert signal.stop_loss == entry - Decimal("1.5") * atr_now
    assert signal.take_profit == entry + 2 * (entry - signal.stop_loss)
    assert signal.entry > ema([c.close for c in window], 200)[-1]  # type: ignore[operator]


def test_rsi_trend_is_silent_on_every_candle_without_a_cross() -> None:
    candles = _uptrend_pullback_rebound()
    (cross,) = _cross_indices(candles, up=True)

    others = [i for i in range(STRATEGY.required_candles, len(candles) + 1) if i != cross + 1]

    assert all(STRATEGY.evaluate(candles[:n]) is None for n in others)


def test_rsi_trend_ignores_cross_below_ema200() -> None:
    # Downtrend: the same RSI cross up through 30 happens, but close < EMA200.
    closes = [Decimal(1000 - i) for i in range(TREND_LENGTH)]
    closes += [closes[-1] - i for i in range(1, PULLBACK + 1)]
    closes += [closes[-1] + 3 * i for i in range(1, 10)]
    candles = candles_from_closes(closes)
    assert _cross_indices(candles, up=True)

    assert all(STRATEGY.evaluate(candles[:n]) is None for n in range(215, len(candles) + 1))


def test_rsi_trend_goes_short_when_rsi_crosses_down_70_below_ema200() -> None:
    candles = _downtrend_rally_drop()
    (cross,) = _cross_indices(candles, up=False)

    signal = STRATEGY.evaluate(candles[: cross + 1])

    assert signal is not None
    window = candles[: cross + 1][-STRATEGY.required_candles :]
    atr_now = atr(window)[-1]
    assert atr_now is not None
    assert signal.side is Side.SELL
    assert signal.stop_loss == signal.entry + Decimal("1.5") * atr_now
    assert signal.take_profit == signal.entry - 2 * (signal.stop_loss - signal.entry)


def test_rsi_trend_ignores_cross_down_above_ema200() -> None:
    closes = [Decimal(100 + i) for i in range(TREND_LENGTH)]
    closes += [closes[-1] + i for i in range(1, PULLBACK + 1)]
    closes += [closes[-1] - 3 * i for i in range(1, 10)]
    candles = candles_from_closes(closes)
    assert _cross_indices(candles, up=False)

    assert all(STRATEGY.evaluate(candles[:n]) is None for n in range(215, len(candles) + 1))


def test_rsi_trend_ignores_flat_market() -> None:
    candles = candles_from_closes([Decimal(100)] * 300)

    assert STRATEGY.evaluate(candles) is None
