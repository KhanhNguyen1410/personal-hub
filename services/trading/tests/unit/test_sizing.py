"""Position size: 1 % of equity at the stop, capped by margin, rounded the safe way."""

from decimal import Decimal

import pytest
from builders import instrument, limits

from trading.domain.errors import SizeBelowMinimum
from trading.domain.market import InstrumentRules, Side
from trading.domain.sizing import position_size, round_stop, round_target

EQUITY = Decimal(10000)
ENTRY = Decimal(100)
FREE = limits(taker_fee="0", slippage="0")  # distance-only sizing; costs are tested below


def test_size_risks_one_percent_of_equity_at_stop() -> None:
    qty, _ = position_size(
        equity=EQUITY, entry=ENTRY, stop_loss=Decimal(98), rules=instrument(), limits=FREE
    )

    # 10000 × 1% / 2 = 50, below the margin cap of 10000 × 20% × 3 / 100 = 60.
    assert qty == Decimal(50)


def test_size_capped_by_margin_fraction_and_leverage() -> None:
    qty, leverage = position_size(
        equity=EQUITY, entry=ENTRY, stop_loss=Decimal("99.9"), rules=instrument(), limits=limits()
    )

    # By risk alone: 10000 × 1% / 0.1 = 1000; margin allows 10000 × 20% × 3 / 100 = 60.
    assert leverage == 3
    assert qty == Decimal(60)


@pytest.mark.parametrize(("qty_step", "expected"), [("0.01", "33.33"), ("1", "33"), ("5", "30")])
def test_size_rounds_down_to_qty_step(qty_step: str, expected: str) -> None:
    qty, _ = position_size(
        equity=EQUITY,
        entry=ENTRY,
        stop_loss=Decimal(97),
        rules=instrument(qty_step=qty_step, min_qty=qty_step),
        limits=FREE,
    )

    # 10000 × 1% / 3 = 33.333…, never rounded up.
    assert qty == Decimal(expected)


def test_size_below_min_qty_is_rejected() -> None:
    with pytest.raises(SizeBelowMinimum):
        position_size(
            equity=EQUITY,
            entry=ENTRY,
            stop_loss=Decimal(98),
            rules=instrument(qty_step="1", min_qty="51"),
            limits=limits(),
        )


@pytest.mark.parametrize(
    "rules",
    [
        instrument(qty_step="100", min_qty="0"),
        instrument(max_leverage="0.5", min_qty="0"),
    ],
    ids=["step-rounds-to-zero", "leverage-zero"],
)
def test_size_of_zero_is_rejected_even_without_min_qty(rules: InstrumentRules) -> None:
    with pytest.raises(SizeBelowMinimum):
        position_size(
            equity=EQUITY, entry=ENTRY, stop_loss=Decimal(98), rules=rules, limits=limits()
        )


@pytest.mark.parametrize(
    ("instrument_max", "config_max", "expected"),
    [(100, 3, 3), (2, 3, 2), ("2.5", 3, 2), (10, 10, 10)],
)
def test_leverage_never_exceeds_instrument_or_config_limit(
    instrument_max: int | str, config_max: int, expected: int
) -> None:
    _, leverage = position_size(
        equity=EQUITY,
        entry=ENTRY,
        stop_loss=Decimal(98),
        rules=instrument(max_leverage=instrument_max),
        limits=limits(max_leverage=config_max),
    )

    assert leverage == expected


@pytest.mark.parametrize(
    ("side", "stop", "target", "expected_stop", "expected_target"),
    [
        (Side.BUY, "97.97", "104.07", "97.9", "104.0"),
        (Side.SELL, "102.03", "95.93", "102.1", "96.0"),
        (Side.BUY, "97.9", "104.0", "97.9", "104.0"),
        (Side.SELL, "102.1", "96.0", "102.1", "96.0"),
    ],
)
def test_stop_rounds_away_from_entry_and_target_towards_entry(  # noqa: PLR0913, PLR0917 - one row
    side: Side, stop: str, target: str, expected_stop: str, expected_target: str
) -> None:
    tick = Decimal("0.1")

    assert round_stop(Decimal(stop), side, tick) == Decimal(expected_stop)
    assert round_target(Decimal(target), side, tick) == Decimal(expected_target)


def test_size_includes_fees_and_slippage_in_risk() -> None:
    qty, _ = position_size(
        equity=EQUITY,
        entry=ENTRY,
        stop_loss=Decimal(99),
        rules=instrument(),
        limits=limits(taker_fee="0.0005", slippage="0.0002", max_margin_fraction="1"),
    )

    # Per unit: 1 + 0.0007 × (100 + 99) = 1.1393; 10000 × 1% / 1.1393 = 87.7731…, floored to 0.001.
    assert qty == Decimal("87.773")


def test_zero_costs_keep_the_distance_only_size() -> None:
    qty, _ = position_size(
        equity=EQUITY,
        entry=ENTRY,
        stop_loss=Decimal(98),
        rules=instrument(),
        limits=limits(taker_fee="0", slippage="0"),
    )

    assert qty == Decimal(50)
