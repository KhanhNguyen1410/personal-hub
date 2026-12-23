"""Indicators are Wilder's definitions on Decimal; hand-computed values pin them."""

from decimal import Decimal

from builders import candle
from hypothesis import given
from hypothesis import strategies as st

from trading.domain.indicators import atr, ema, rsi

WILDER_CLOSES = [
    "44.34", "44.09", "44.15", "43.61", "44.33", "44.83", "45.10", "45.42",
    "45.84", "46.08", "45.89", "46.03", "45.61", "46.28", "46.28",
]  # fmt: skip
CENT = Decimal("0.01")


def test_rsi_matches_wilder_reference_series() -> None:
    values = rsi([Decimal(c) for c in WILDER_CLOSES], 14)

    assert values[:14] == [None] * 14
    first = values[14]
    assert first is not None
    # Hand check: gains sum 3.34, losses sum 1.40 over 14 changes, so RSI = 100 * 3.34 / 4.74.
    # The often quoted 70.53 uses unrounded source prices; these two-decimal closes give 70.46.
    assert first.quantize(CENT) == Decimal("70.46")


@given(
    closes=st.lists(
        st.decimals(min_value=1, max_value=10**6, places=2),
        min_size=15,
        max_size=120,
    )
)
def test_rsi_is_between_0_and_100(closes: list[Decimal]) -> None:
    values = rsi(closes, 14)

    assert len(values) == len(closes)
    assert all(v is None or Decimal(0) <= v <= Decimal(100) for v in values)


def test_rsi_of_flat_series_is_50() -> None:
    values = rsi([Decimal(10)] * 20, 14)

    assert values[14:] == [Decimal(50)] * 6


def test_rsi_of_only_gains_is_100() -> None:
    values = rsi([Decimal(i) for i in range(1, 21)], 14)

    assert values[-1] == Decimal(100)


def test_rsi_with_too_few_closes_is_all_none() -> None:
    assert rsi([Decimal(1)] * 14, 14) == [None] * 14


def test_ema_seeds_with_sma() -> None:
    values = ema([Decimal(v) for v in (1, 2, 3, 4, 5, 6)], 3)

    assert values[:2] == [None, None]
    assert values[2] == Decimal(2)  # SMA(1,2,3)
    assert values[3] == Decimal(3)  # 2 + (4-2) * 2/(3+1)
    assert values[4] == Decimal(4)
    assert values[5] == Decimal(5)


def test_ema_with_too_few_values_is_all_none() -> None:
    assert ema([Decimal(1), Decimal(2)], 3) == [None, None]


def test_atr_uses_previous_close_for_gaps() -> None:
    # Candle 1 gaps up: high-low = 2 but |high - previous close| = 12 is the true range.
    candles = [
        candle(10, index=0, high=11, low=9),
        candle(21, index=1, high=22, low=20),
        candle(21, index=2, high=22, low=20),
    ]

    values = atr(candles, 2)

    assert values[:2] == [None, None]
    assert values[2] == Decimal(7)  # mean(TR1=12, TR2=2)


def test_atr_smooths_with_wilder_after_the_seed() -> None:
    candles = [
        candle(10, index=0, high=11, low=9),
        candle(10, index=1, high=11, low=9),
        candle(10, index=2, high=11, low=9),
        candle(10, index=3, high=15, low=9),
    ]

    values = atr(candles, 2)

    assert values[2] == Decimal(2)
    assert values[3] == Decimal(4)  # (2 * (2-1) + 6) / 2
