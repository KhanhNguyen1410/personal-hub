"""Backtest: the live strategies and risk gate replayed over closed candles, in Decimal.

Simulation rules (plan-p4 decision #10): a signal on candle i fills at the open of candle i+1 plus
slippage; stop-loss and take-profit are judged by the high and low of the candles from the fill
candle on; when one candle touches both, the stop counts; the taker fee is charged on the notional
at entry and at exit; the daily limits follow the Ho Chi Minh business day; a position still open
at the end of the data closes at the last close. Approval and the pre-order price recheck are not
simulated.
"""

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Final, Literal

from hub_common.temporal.time import business_date
from trading.domain.market import Candle, InstrumentRules, Side, Signal
from trading.domain.risk import OrderPlan, RiskContext, RiskLimits, evaluate_risk
from trading.domain.strategies import Strategy

ExitReason = Literal["stop_loss", "take_profit", "end_of_data"]

# Ratios are rounded to 8 places so golden files do not carry 28-digit tails.
RATIO_PLACES: Final = Decimal("0.00000001")


@dataclass(frozen=True, slots=True, kw_only=True)
class BacktestConfig:
    limits: RiskLimits
    rules: InstrumentRules
    starting_equity: Decimal
    taker_fee: Decimal
    slippage: Decimal


@dataclass(frozen=True, slots=True, kw_only=True)
class BacktestTrade:
    """One round trip. `pnl` is net of both fees; `fees` is their sum."""

    side: Side
    entry_at: datetime
    exit_at: datetime
    entry: Decimal
    exit: Decimal
    qty: Decimal
    pnl: Decimal
    fees: Decimal
    exit_reason: ExitReason


@dataclass(frozen=True, slots=True, kw_only=True)
class BacktestReport:
    """`win_rate` and `max_drawdown` are fractions; `profit_factor` is None without a loss."""

    trades: tuple[BacktestTrade, ...]
    final_equity: Decimal
    net_pnl: Decimal
    win_rate: Decimal
    profit_factor: Decimal | None
    expectancy: Decimal
    max_drawdown: Decimal


@dataclass(frozen=True, slots=True, kw_only=True)
class _Exit:
    price: Decimal
    reason: ExitReason


@dataclass(frozen=True, slots=True, kw_only=True)
class _Position:
    side: Side
    entry_at: datetime
    entry: Decimal
    qty: Decimal
    stop: Decimal
    target: Decimal


@dataclass(slots=True)
class _Sim:
    """Mutable state of one run; it never leaves this module."""

    equity: Decimal
    day: date | None = None
    day_start_equity: Decimal = Decimal(0)
    trades_today: int = 0
    position: _Position | None = None
    pending: Signal | None = None
    trades: list[BacktestTrade] = field(default_factory=list)


def _roll_day(sim: _Sim, candle: Candle) -> None:
    day = business_date(candle.open_at)
    if day != sim.day:
        sim.day = day
        sim.day_start_equity = sim.equity
        sim.trades_today = 0


def _fill_price(signal: Signal, open_price: Decimal, slippage: Decimal) -> Decimal:
    # WATCH: trượt giá luôn bất lợi: mua đắt hơn, bán rẻ hơn open.
    factor = 1 + slippage if signal.side is Side.BUY else 1 - slippage
    return open_price * factor


def _open_position(sim: _Sim, candle: Candle, config: BacktestConfig) -> None:
    signal, sim.pending = sim.pending, None
    if signal is None:
        return
    fill = _fill_price(signal, candle.open, config.slippage)
    context = RiskContext(
        equity=sim.equity,
        day_start_equity=sim.day_start_equity,
        trades_today=sim.trades_today,
        open_symbols=frozenset(),
        halted=False,
    )
    # LEARN: live pass 2 cũng neo entry vào giá mới; ở đây là giá khớp mô phỏng, để rủi ro đã
    # tính khớp với giá vào thật.
    plan = evaluate_risk(replace(signal, entry=fill), context, config.rules, config.limits)
    if not isinstance(plan, OrderPlan):
        return
    sim.trades_today += 1
    sim.position = _Position(
        side=plan.side,
        entry_at=candle.open_at,
        entry=fill,
        qty=plan.qty,
        stop=plan.stop_loss,
        target=plan.take_profit,
    )


def _touched_exit(position: _Position, candle: Candle) -> _Exit | None:
    if position.side is Side.BUY:
        stop_hit = candle.low <= position.stop
        target_hit = candle.high >= position.target
    else:
        stop_hit = candle.high >= position.stop
        target_hit = candle.low <= position.target
    # WATCH: cùng nến chạm cả hai thì tính SL (không biết thứ tự bên trong nến → chọn bi quan).
    if stop_hit:
        return _Exit(price=position.stop, reason="stop_loss")
    if target_hit:
        return _Exit(price=position.target, reason="take_profit")
    return None


def _close(sim: _Sim, exit_: _Exit, at: datetime, config: BacktestConfig) -> None:
    position = sim.position
    if position is None:
        return
    direction = 1 if position.side is Side.BUY else -1
    gross = direction * (exit_.price - position.entry) * position.qty
    fees = (position.entry + exit_.price) * position.qty * config.taker_fee
    pnl = gross - fees
    sim.equity += pnl
    sim.position = None
    sim.trades.append(
        BacktestTrade(
            side=position.side,
            entry_at=position.entry_at,
            exit_at=at,
            entry=position.entry,
            exit=exit_.price,
            qty=position.qty,
            pnl=pnl,
            fees=fees,
            exit_reason=exit_.reason,
        )
    )


def _step(sim: _Sim, candle: Candle, config: BacktestConfig) -> None:
    _roll_day(sim, candle)
    _open_position(sim, candle, config)
    if sim.position is not None:
        touched = _touched_exit(sim.position, candle)
        if touched is not None:
            _close(sim, touched, candle.open_at, config)


def run_backtest(
    candles: Iterable[Candle], strategy: Strategy, config: BacktestConfig
) -> BacktestReport:
    """Replay `strategy` over `candles` (oldest first) and report the closed trades."""
    sim = _Sim(equity=config.starting_equity)
    window: deque[Candle] = deque(maxlen=strategy.required_candles)
    last: Candle | None = None
    for candle in candles:
        window.append(candle)
        _step(sim, candle, config)
        last = candle
        if sim.position is None:
            sim.pending = strategy.evaluate(list(window))
    if last is not None:
        end = _Exit(price=last.close, reason="end_of_data")
        _close(sim, end, last.open_at, config)
    return build_report(tuple(sim.trades), config.starting_equity)


def _ratio(numerator: Decimal, denominator: Decimal) -> Decimal:
    return (numerator / denominator).quantize(RATIO_PLACES)


def _max_drawdown(trades: tuple[BacktestTrade, ...], starting_equity: Decimal) -> Decimal:
    equity = peak = starting_equity
    worst = Decimal(0)
    for trade in trades:
        equity += trade.pnl
        peak = max(peak, equity)
        worst = max(worst, (peak - equity) / peak)
    return worst.quantize(RATIO_PLACES)


def build_report(trades: tuple[BacktestTrade, ...], starting_equity: Decimal) -> BacktestReport:
    net = sum((t.pnl for t in trades), Decimal(0))
    wins = [t.pnl for t in trades if t.pnl > 0]
    losses = [-t.pnl for t in trades if t.pnl < 0]
    count = Decimal(len(trades))
    return BacktestReport(
        trades=trades,
        final_equity=starting_equity + net,
        net_pnl=net,
        win_rate=_ratio(Decimal(len(wins)), count) if trades else Decimal(0),
        profit_factor=_ratio(sum(wins, Decimal(0)), sum(losses, Decimal(0))) if losses else None,
        expectancy=net / count if trades else Decimal(0),
        max_drawdown=_max_drawdown(trades, starting_equity),
    )


def _trade_json(trade: BacktestTrade) -> dict[str, object]:
    return {
        "side": trade.side.value,
        "entry_at": trade.entry_at.isoformat(),
        "exit_at": trade.exit_at.isoformat(),
        "entry": str(trade.entry),
        "exit": str(trade.exit),
        "qty": str(trade.qty),
        "pnl": str(trade.pnl),
        "fees": str(trade.fees),
        "exit_reason": trade.exit_reason,
    }


def report_to_json(report: BacktestReport) -> dict[str, object]:
    """JSON-ready report: numbers are strings, keys in a fixed order (golden files compare it)."""
    return {
        "trades": [_trade_json(t) for t in report.trades],
        "final_equity": str(report.final_equity),
        "net_pnl": str(report.net_pnl),
        "win_rate": str(report.win_rate),
        "profit_factor": None if report.profit_factor is None else str(report.profit_factor),
        "expectancy": str(report.expectancy),
        "max_drawdown": str(report.max_drawdown),
    }
