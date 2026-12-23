"""Risk budget with costs: loss at the stop, fees and slippage included, stays within 1 %."""

from decimal import Decimal

from builders import instrument, limits, risk_context, signal
from hypothesis import given, settings
from hypothesis import strategies as st

from trading.domain.errors import SizeBelowMinimum
from trading.domain.market import Side
from trading.domain.risk import OrderPlan, evaluate_risk
from trading.domain.sizing import per_unit_risk, position_size

PROPERTY_EXAMPLES = 500


def test_per_unit_risk_adds_costs_on_entry_and_stop_legs() -> None:
    result = per_unit_risk(Decimal(100), Decimal(99), limits(taker_fee="0.0005", slippage="0.0002"))

    assert result == Decimal("1.1393")


def test_order_plan_risk_amount_includes_costs() -> None:
    trade = signal(entry="100.0", stop_loss="97.9", take_profit="104.0")

    outcome = evaluate_risk(trade, risk_context(), instrument(), limits())

    assert isinstance(outcome, OrderPlan)
    assert outcome.risk_amount == outcome.qty * per_unit_risk(
        Decimal("100.0"), outcome.stop_loss, limits()
    )


@settings(max_examples=PROPERTY_EXAMPLES)
@given(
    equity=st.decimals(min_value=50, max_value=10**6, places=2),
    entry=st.decimals(min_value=1, max_value=10**5, places=2),
    stop_fraction=st.decimals(min_value="0.0001", max_value="0.5", places=4),
    fee=st.decimals(min_value=0, max_value="0.002", places=4),
    slippage=st.decimals(min_value=0, max_value="0.002", places=4),
    side=st.sampled_from(Side),
)
def test_loss_at_stop_including_costs_never_exceeds_risk_budget(  # noqa: PLR0913, PLR0917 - hypothesis inputs
    equity: Decimal,
    entry: Decimal,
    stop_fraction: Decimal,
    fee: Decimal,
    slippage: Decimal,
    side: Side,
) -> None:
    distance = entry * stop_fraction
    stop = entry - distance if side is Side.BUY else entry + distance
    risk_limits = limits(taker_fee=fee, slippage=slippage)
    rules = instrument(min_qty="0")

    try:
        qty, _ = position_size(
            equity=equity, entry=entry, stop_loss=stop, rules=rules, limits=risk_limits
        )
    except SizeBelowMinimum:  # a tiny budget may round to zero: valid outcome
        return

    assert qty * per_unit_risk(entry, stop, risk_limits) <= equity * risk_limits.risk_per_trade
