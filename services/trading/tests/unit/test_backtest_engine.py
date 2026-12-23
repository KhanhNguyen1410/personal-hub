"""Backtest engine on hand-made candles: every number below can be worked out on paper."""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import datetime
from decimal import Decimal

from builders import SYMBOL, candle, instrument, limits, signal

from trading.domain.backtest import BacktestConfig, run_backtest
from trading.domain.market import Candle, Side, Signal

FEE = Decimal("0.00055")
SLIPPAGE = Decimal("0.0002")
ONE_PERCENT_FLAT = Decimal(100)


class Scripted:
    """A strategy that fires the given signals when their candle index closes."""

    name = "scripted"
    required_candles = 1

    def __init__(self, signals: Mapping[int, Signal], candles: Sequence[Candle]) -> None:
        self._by_time: dict[datetime, Signal] = {
            candles[i].open_at: replace(
                s, candle_open_at=candles[i].open_at, entry=candles[i].close
            )
            for i, s in signals.items()
        }

    def evaluate(self, candles: Sequence[Candle]) -> Signal | None:
        return self._by_time.get(candles[-1].open_at)


def bar(  # noqa: PLR0913 - test builder, numbers keyword-only
    index: int, *, open_: str, high: str, low: str, close: str
) -> Candle:
    return replace(candle(close, index=index, high=high, low=low), open=Decimal(open_))


def flat(index: int, price: str = "100") -> Candle:
    return bar(index, open_=price, high=price, low=price, close=price)


def config(**overrides: object) -> BacktestConfig:
    base = BacktestConfig(
        limits=limits(),
        rules=instrument(),
        starting_equity=Decimal(10000),
        taker_fee=FEE,
        slippage=SLIPPAGE,
    )
    return replace(base, **overrides)  # type: ignore[arg-type]


def long_signal(*, stop: str = "90", target: str = "120") -> Signal:
    return signal(entry=100, stop_loss=stop, take_profit=target)


def test_entry_fills_at_next_candle_open_plus_slippage() -> None:
    candles = [flat(0), bar(1, open_="101", high="101", low="101", close="101"), flat(2)]
    strategy = Scripted({0: long_signal()}, candles)

    report = run_backtest(candles, strategy, config())

    assert report.trades[0].entry == Decimal(101) * (1 + SLIPPAGE)
    assert report.trades[0].entry_at == candles[1].open_at


def test_short_entry_fills_at_open_minus_slippage() -> None:
    candles = [flat(0), bar(1, open_="101", high="101", low="101", close="101"), flat(2)]
    short = signal(side=Side.SELL, entry=100, stop_loss=110, take_profit=80)
    strategy = Scripted({0: short}, candles)

    report = run_backtest(candles, strategy, config())

    assert report.trades[0].entry == Decimal(101) * (1 - SLIPPAGE)


def test_stop_loss_exit_when_low_touches_stop() -> None:
    candles = [flat(0), flat(1), bar(2, open_="100", high="100", low="90", close="95")]
    strategy = Scripted({0: long_signal()}, candles)

    report = run_backtest(candles, strategy, config())

    trade = report.trades[0]
    assert (trade.exit_reason, trade.exit, trade.exit_at) == (
        "stop_loss",
        Decimal("90.0"),
        candles[2].open_at,
    )
    assert trade.pnl < 0


def test_take_profit_exit_when_high_touches_target() -> None:
    candles = [flat(0), flat(1), bar(2, open_="100", high="121", low="100", close="115")]
    strategy = Scripted({0: long_signal()}, candles)

    report = run_backtest(candles, strategy, config())

    assert (report.trades[0].exit_reason, report.trades[0].exit) == ("take_profit", Decimal(120))
    assert report.trades[0].pnl > 0


def test_stop_is_checked_on_the_entry_candle_itself() -> None:
    candles = [flat(0), bar(1, open_="100", high="100", low="89", close="95"), flat(2)]
    strategy = Scripted({0: long_signal()}, candles)

    report = run_backtest(candles, strategy, config())

    assert report.trades[0].exit_reason == "stop_loss"
    assert report.trades[0].exit_at == candles[1].open_at


def test_both_stop_and_target_in_one_candle_counts_as_stop() -> None:
    candles = [flat(0), flat(1), bar(2, open_="100", high="125", low="85", close="100")]
    strategy = Scripted({0: long_signal()}, candles)

    report = run_backtest(candles, strategy, config())

    assert report.trades[0].exit_reason == "stop_loss"


def test_fees_charged_on_entry_and_exit_notional() -> None:
    candles = [flat(0), flat(1), bar(2, open_="100", high="100", low="90", close="95")]
    strategy = Scripted({0: long_signal()}, candles)

    trade = run_backtest(candles, strategy, config()).trades[0]

    expected_fees = trade.qty * trade.entry * FEE + trade.qty * trade.exit * FEE
    assert trade.fees == expected_fees
    assert trade.pnl == (trade.exit - trade.entry) * trade.qty - expected_fees


def test_sizing_uses_the_simulated_fill_price() -> None:
    candles = [flat(0), bar(1, open_="105", high="105", low="105", close="105"), flat(2, "105")]
    strategy = Scripted({0: long_signal(stop="95")}, candles)

    free = config(limits=limits(taker_fee="0", slippage="0"))  # isolate the fill-price effect
    trade = run_backtest(candles, strategy, free).trades[0]

    # Risk 1 % of 10 000 over fill - stop, qty rounded down to the 0.001 step.
    fill = Decimal(105) * (1 + SLIPPAGE)
    exact = Decimal(100) / (fill - 95)
    assert trade.qty == exact.quantize(Decimal("0.001"), rounding="ROUND_FLOOR")


def test_no_new_entry_while_a_position_is_open() -> None:
    candles = [flat(i) for i in range(6)]
    strategy = Scripted({0: long_signal(), 1: long_signal(), 2: long_signal()}, candles)

    report = run_backtest(candles, strategy, config())

    assert len(report.trades) == 1
    assert report.trades[0].entry_at == candles[1].open_at


def test_daily_loss_limit_blocks_entries_until_next_business_day() -> None:
    # Candle 68 is 00:00 on 2 January in Ho Chi Minh City (17:00 UTC); UTC midnight is candle 96.
    candles = [flat(i) for i in range(80)]
    for stopped in (2, 5):
        candles[stopped] = bar(stopped, open_="100", high="100", low="89", close="95")
    signals = {i: long_signal() for i in (0, 3, 6, 70)}
    strategy = Scripted(signals, candles)
    two_percent = config(limits=limits(risk_per_trade="0.02", max_margin_fraction="1"))

    report = run_backtest(candles, strategy, two_percent)

    entries = [t.entry_at for t in report.trades]
    assert entries == [candles[1].open_at, candles[4].open_at, candles[71].open_at]


def test_open_position_closes_at_end_of_data() -> None:
    candles = [flat(0), flat(1), bar(2, open_="100", high="101", low="99", close="101")]
    strategy = Scripted({0: long_signal()}, candles)

    trade = run_backtest(candles, strategy, config()).trades[0]

    assert (trade.exit_reason, trade.exit, trade.exit_at) == (
        "end_of_data",
        Decimal(101),
        candles[2].open_at,
    )


def test_signal_rejected_by_risk_gate_opens_no_trade() -> None:
    candles = [flat(0), flat(1), flat(2)]
    strategy = Scripted({0: long_signal()}, candles)
    tiny = config(rules=instrument(min_qty="1000"))

    assert run_backtest(candles, strategy, tiny).trades == ()


def test_signal_on_the_last_candle_has_no_next_candle_to_fill() -> None:
    candles = [flat(0), flat(1)]
    strategy = Scripted({1: long_signal()}, candles)

    assert run_backtest(candles, strategy, config()).trades == ()


def test_equity_compounds_over_trades() -> None:
    candles = [flat(i) for i in range(8)]
    candles[2] = bar(2, open_="100", high="100", low="89", close="95")
    strategy = Scripted({0: long_signal(), 3: long_signal()}, candles)

    report = run_backtest(candles, strategy, config())

    assert report.final_equity == Decimal(10000) + sum(t.pnl for t in report.trades)
    assert SYMBOL == "BTCUSDT"
