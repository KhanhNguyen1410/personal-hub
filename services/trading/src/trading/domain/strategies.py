"""Two strategies as pure functions of closed candles; backtest and live trading share them."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Protocol

from trading.domain.indicators import atr, ema, rsi
from trading.domain.market import Candle, Side, Signal

REWARD_RISK = Decimal(2)

RSI_PERIOD = 14
RSI_OVERSOLD = Decimal(30)
RSI_OVERBOUGHT = Decimal(70)
TREND_EMA_PERIOD = 200
ATR_PERIOD = 14
ATR_STOP_MULTIPLE = Decimal("1.5")
RSI_TREND_CANDLES = TREND_EMA_PERIOD + RSI_PERIOD + 1  # EMA200 plus a little RSI warm-up

RANGE_CANDLES = 20
RETEST_WINDOW = 5
RETEST_TOLERANCE = Decimal("0.001")
BREAKOUT_RETEST_CANDLES = RANGE_CANDLES + RETEST_WINDOW + 2


class Strategy(Protocol):
    name: str
    required_candles: int

    def evaluate(self, candles: Sequence[Candle]) -> Signal | None:
        """Look at the last candle, which must be closed; `None` when there is no signal."""
        ...


def _signal(*, last: Candle, name: str, side: Side, stop_loss: Decimal) -> Signal | None:
    entry = last.close
    risk = abs(entry - stop_loss)
    if risk == 0:
        return None  # no distance to the stop means no position can be sized
    direction = 1 if side is Side.BUY else -1
    return Signal(
        symbol=last.symbol,
        side=side,
        strategy=name,
        candle_open_at=last.open_at,
        entry=entry,
        stop_loss=stop_loss,
        take_profit=entry + direction * REWARD_RISK * risk,
    )


class RsiTrend:
    """RSI crosses back out of an extreme in the direction of the EMA200 trend."""

    name = "rsi_trend"
    required_candles = RSI_TREND_CANDLES

    def evaluate(self, candles: Sequence[Candle]) -> Signal | None:
        if len(candles) < self.required_candles:
            return None
        # WATCH: cắt về đúng `required_candles` nến cuối để kết quả không phụ thuộc độ dài lịch sử
        # (EMA seed bằng SMA của đoạn đầu), nên backtest và chạy thật ra cùng một tín hiệu.
        window = list(candles[-self.required_candles :])
        closes = [c.close for c in window]
        rsi_values = rsi(closes, RSI_PERIOD)
        trend = ema(closes, TREND_EMA_PERIOD)[-1]
        atr_now = atr(window, ATR_PERIOD)[-1]
        previous, now = rsi_values[-2], rsi_values[-1]
        if previous is None or now is None or trend is None or atr_now is None:
            return None
        last = window[-1]
        distance = ATR_STOP_MULTIPLE * atr_now
        if previous < RSI_OVERSOLD <= now and last.close > trend:
            stop = last.close - distance
            return _signal(last=last, name=self.name, side=Side.BUY, stop_loss=stop)
        if previous > RSI_OVERBOUGHT >= now and last.close < trend:
            stop = last.close + distance
            return _signal(last=last, name=self.name, side=Side.SELL, stop_loss=stop)
        return None


def _is_retest(candle: Candle, level: Decimal, side: Side) -> bool:
    if side is Side.BUY:
        return candle.low <= level * (1 + RETEST_TOLERANCE) and candle.close > level
    return candle.high >= level * (1 - RETEST_TOLERANCE) and candle.close < level


def _is_breakout(candle: Candle, level: Decimal, side: Side) -> bool:
    return candle.close > level if side is Side.BUY else candle.close < level


def _level(candles: Sequence[Candle], side: Side) -> Decimal:
    if side is Side.BUY:
        return max(c.high for c in candles)
    return min(c.low for c in candles)


class BreakoutRetest:
    """Close beyond the 20-candle range, retest the broken level within 5 candles and hold."""

    name = "breakout_retest"
    required_candles = BREAKOUT_RETEST_CANDLES

    def evaluate(self, candles: Sequence[Candle]) -> Signal | None:
        if len(candles) < self.required_candles:
            return None
        for side in (Side.BUY, Side.SELL):
            signal = self._first_retest(candles, side)
            if signal is not None:
                return signal
        return None

    def _first_retest(self, candles: Sequence[Candle], side: Side) -> Signal | None:
        current = len(candles) - 1
        for breakout in range(current - RETEST_WINDOW, current):
            level = _level(candles[breakout - RANGE_CANDLES : breakout], side)
            if not _is_breakout(candles[breakout], level, side):
                continue
            earlier = candles[breakout + 1 : current]
            if any(_is_retest(c, level, side) for c in earlier):
                continue  # one breakout, one trade: its first retest is already gone
            if _is_retest(candles[current], level, side):
                last = candles[current]
                # WATCH: SL đúng bằng đáy/đỉnh nến retest; làm tròn tick để Task 3 (sizing) lo.
                stop = last.low if side is Side.BUY else last.high
                return _signal(last=last, name=self.name, side=side, stop_loss=stop)
        return None


STRATEGIES: Mapping[str, Strategy] = MappingProxyType(
    {RsiTrend.name: RsiTrend(), BreakoutRetest.name: BreakoutRetest()}
)


MANUAL_STRATEGY = "manual"


def manual_signal(  # noqa: PLR0913 - one value per field of the signal, all keyword-only
    *, symbol: str, side: Side, price: Decimal, stop_pct: Decimal, candle_open_at: datetime
) -> Signal:
    """A hand-made signal for `force-signal`: stop `stop_pct` away from `price`, target at 2R.

    It still goes through the risk gate and the approval like any other signal.

    Raises:
        ValueError: `stop_pct` is not a fraction strictly between 0 and 1.
    """
    if not Decimal(0) < stop_pct < Decimal(1):
        message = f"stop_pct must be a fraction between 0 and 1, got {stop_pct}"
        raise ValueError(message)
    risk = price * stop_pct
    sign = 1 if side is Side.BUY else -1
    return Signal(
        symbol=symbol,
        side=side,
        strategy=MANUAL_STRATEGY,
        candle_open_at=candle_open_at,
        entry=price,
        stop_loss=price - sign * risk,
        take_profit=price + sign * risk * REWARD_RISK,
    )
