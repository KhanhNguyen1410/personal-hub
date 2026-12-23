"""breakout_retest: break the 20-candle range, retest it within 5 candles, hold."""

from decimal import Decimal

from builders import candles_from_rows

from trading.domain.market import Candle, Side
from trading.domain.strategies import BreakoutRetest

STRATEGY = BreakoutRetest()
Row = tuple[int | str, int | str, int | str]  # high, low, close

RANGE: list[Row] = [(100, 98, 99)] * 24
BREAKOUT: Row = (104, 99, 103)  # closes above the range high (100)
AWAY: Row = (104, 103, "103.5")  # stays above, no touch of 100
RETEST: Row = (103, "100.05", 102)  # low within 0.1% of 100, closes above
FAILED_RETEST: Row = (103, "100.05", "99.5")  # closes back inside the range

SUPPORT: list[Row] = [(102, 100, 101)] * 24
BREAKDOWN: Row = (101, 96, 97)  # closes below the range low (100)
AWAY_DOWN: Row = (97, 96, "96.5")
RETEST_DOWN: Row = (100, 97, 98)  # high reaches the broken support (100), closes below


def _candles(rows: list[Row]) -> list[Candle]:
    return candles_from_rows(rows)


def test_breakout_retest_goes_long_on_retest_within_five_candles() -> None:
    signal = STRATEGY.evaluate(_candles([*RANGE, BREAKOUT, AWAY, AWAY, RETEST]))

    assert signal is not None
    assert signal.side is Side.BUY
    assert signal.strategy == "breakout_retest"
    assert signal.entry == Decimal(102)
    assert signal.stop_loss == Decimal("100.05")
    assert signal.take_profit == Decimal(102) + 2 * (Decimal(102) - Decimal("100.05"))


def test_breakout_retest_accepts_retest_on_the_fifth_candle_after_the_breakout() -> None:
    rows = [*RANGE, BREAKOUT, AWAY, AWAY, AWAY, AWAY, RETEST]

    assert STRATEGY.evaluate(_candles(rows)) is not None


def test_breakout_retest_ignores_retest_after_five_candles() -> None:
    rows = [*RANGE, BREAKOUT, AWAY, AWAY, AWAY, AWAY, AWAY, RETEST]

    assert STRATEGY.evaluate(_candles(rows)) is None


def test_breakout_retest_ignores_retest_that_closes_back_inside() -> None:
    assert STRATEGY.evaluate(_candles([*RANGE, BREAKOUT, AWAY, FAILED_RETEST])) is None


def test_breakout_retest_ignores_candle_that_does_not_touch_the_zone() -> None:
    assert STRATEGY.evaluate(_candles([*RANGE, BREAKOUT, AWAY, AWAY])) is None


def test_breakout_retest_puts_stop_below_retest_low() -> None:
    signal = STRATEGY.evaluate(_candles([*RANGE, BREAKOUT, AWAY, (103, 100, 102)]))

    assert signal is not None
    assert signal.stop_loss == Decimal(100)
    assert signal.stop_loss < signal.entry


def test_breakout_retest_signals_only_the_first_retest_of_a_breakout() -> None:
    rows = [*RANGE, BREAKOUT, AWAY, RETEST, RETEST]

    assert STRATEGY.evaluate(_candles(rows[:-1])) is not None
    assert STRATEGY.evaluate(_candles(rows)) is None


def test_breakout_retest_goes_short_on_retest_of_broken_support() -> None:
    signal = STRATEGY.evaluate(_candles([*SUPPORT, BREAKDOWN, AWAY_DOWN, RETEST_DOWN]))

    assert signal is not None
    assert signal.side is Side.SELL
    assert signal.entry == Decimal(98)
    assert signal.stop_loss == Decimal(100)
    assert signal.take_profit == Decimal(98) - 2 * (Decimal(100) - Decimal(98))


def test_breakout_retest_short_ignores_retest_that_closes_back_inside() -> None:
    rows = [*SUPPORT, BREAKDOWN, AWAY_DOWN, (100, 97, 101)]

    assert STRATEGY.evaluate(_candles(rows)) is None


def test_breakout_retest_ignores_zero_risk_retest() -> None:
    rows = [*RANGE, BREAKOUT, (102, 102, 102)]  # low == close: nothing to risk, zone untouched

    assert STRATEGY.evaluate(_candles(rows)) is None
