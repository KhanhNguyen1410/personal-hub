"""Pre-order recheck: an approved trade is cancelled if the price moved on."""

from decimal import Decimal

import pytest
from builders import signal

from trading.domain.market import Side
from trading.domain.risk import Rejected, RejectReason, recheck_before_order

MAX_DRIFT = Decimal("0.003")


def _reason(outcome: Rejected | None) -> RejectReason | None:
    return None if outcome is None else outcome.reason


@pytest.mark.parametrize("side", list(Side))
def test_recheck_cancels_when_price_drifted_more_than_limit(side: Side) -> None:
    trade = signal(side=side, entry=100, stop_loss=98 if side is Side.BUY else 102)

    assert _reason(recheck_before_order(trade, Decimal("100.31"), MAX_DRIFT)) is (
        RejectReason.STALE_PRICE
    )
    assert _reason(recheck_before_order(trade, Decimal("99.69"), MAX_DRIFT)) is (
        RejectReason.STALE_PRICE
    )
    assert recheck_before_order(trade, Decimal("100.29"), MAX_DRIFT) is None
    assert recheck_before_order(trade, Decimal("99.71"), MAX_DRIFT) is None


@pytest.mark.parametrize(
    ("side", "stop", "last"),
    [
        (Side.BUY, 98, "98"),
        (Side.BUY, "99.9", "99.8"),
        (Side.SELL, 102, "102"),
        (Side.SELL, "100.1", "100.2"),
    ],
)
def test_recheck_cancels_when_stop_already_hit(side: Side, stop: int | str, last: str) -> None:
    trade = signal(side=side, entry=100, stop_loss=stop)

    outcome = recheck_before_order(trade, Decimal(last), MAX_DRIFT)

    # Checked before drift: with a stop this close both apply, and "stop hit" is the true reason.
    assert _reason(outcome) is RejectReason.STOP_ALREADY_HIT


def test_recheck_accepts_drift_exactly_at_limit() -> None:
    trade = signal(entry=100, stop_loss=98)

    assert recheck_before_order(trade, Decimal("100.3"), MAX_DRIFT) is None
