"""Builders for candles, so tests state only the numbers that matter."""

from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from trading.domain.market import Candle, InstrumentRules, Side, Signal
from trading.domain.risk import RiskContext, RiskLimits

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


def signal(  # noqa: PLR0913 - test builder, every argument keyword-only and optional
    *,
    side: Side | None = None,
    entry: Decimal | str | int = 100,
    stop_loss: Decimal | str | int = 98,
    take_profit: Decimal | str | int = 104,
    symbol: str = SYMBOL,
) -> Signal:
    """A signal with round prices; long by default."""
    return Signal(
        symbol=symbol,
        side=Side.BUY if side is None else side,
        strategy="rsi_trend",
        candle_open_at=START,
        entry=Decimal(entry),
        stop_loss=Decimal(stop_loss),
        take_profit=Decimal(take_profit),
    )


def instrument(
    *,
    tick_size: Decimal | str = "0.1",
    qty_step: Decimal | str = "0.001",
    min_qty: Decimal | str = "0.001",
    max_leverage: Decimal | str | int = 100,
) -> InstrumentRules:
    return InstrumentRules(
        symbol=SYMBOL,
        tick_size=Decimal(tick_size),
        qty_step=Decimal(qty_step),
        min_qty=Decimal(min_qty),
        max_leverage=Decimal(max_leverage),
    )


def limits(  # noqa: PLR0913 - test builder, every argument keyword-only and optional
    *,
    risk_per_trade: Decimal | str = "0.01",
    max_daily_loss: Decimal | str = "0.03",
    max_margin_fraction: Decimal | str = "0.2",
    max_trades_per_day: int = 5,
    max_leverage: int = 3,
    taker_fee: Decimal | str = "0.0005",
    slippage: Decimal | str = "0.0002",
) -> RiskLimits:
    """The agreed P4 limits unless a test overrides one."""
    return RiskLimits(
        risk_per_trade=Decimal(risk_per_trade),
        max_daily_loss=Decimal(max_daily_loss),
        max_margin_fraction=Decimal(max_margin_fraction),
        max_trades_per_day=max_trades_per_day,
        max_leverage=max_leverage,
        taker_fee=Decimal(taker_fee),
        slippage=Decimal(slippage),
    )


def risk_context(  # noqa: PLR0913 - test builder, every argument keyword-only and optional
    *,
    equity: Decimal | str | int = 10000,
    day_start_equity: Decimal | str | int = 10000,
    trades_today: int = 0,
    open_symbols: Iterable[str] = (),
    halted: bool = False,
) -> RiskContext:
    return RiskContext(
        equity=Decimal(equity),
        day_start_equity=Decimal(day_start_equity),
        trades_today=trades_today,
        open_symbols=frozenset(open_symbols),
        halted=halted,
    )


def stored_signal(
    *, symbol: str = SYMBOL, strategy: str = "rsi_trend", candle_index: int = 0
) -> Signal:
    """A signal for the journal tests: long, with a distinct key per (symbol, strategy, candle)."""
    return replace(
        signal(symbol=symbol), strategy=strategy, candle_open_at=START + STEP * candle_index
    )
