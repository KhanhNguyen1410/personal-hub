"""Risk gate: one test per limit of spec §4.1, then the property that bounds the loss."""

from decimal import Decimal

import pytest
from builders import instrument, limits, risk_context, signal
from hypothesis import given, settings
from hypothesis import strategies as st

from trading.domain.market import Side
from trading.domain.risk import OrderPlan, Rejected, RejectReason, RiskContext, evaluate_risk

PROPERTY_EXAMPLES = 500


def _reason(outcome: OrderPlan | Rejected) -> RejectReason | None:
    return outcome.reason if isinstance(outcome, Rejected) else None


def test_order_rejected_when_halted() -> None:
    outcome = evaluate_risk(signal(), risk_context(halted=True), instrument(), limits())

    assert _reason(outcome) is RejectReason.HALTED


def test_order_rejected_when_daily_loss_limit_reached() -> None:
    at_limit = risk_context(equity=9700, day_start_equity=10000)
    under_limit = risk_context(equity=9701, day_start_equity=10000)

    assert _reason(evaluate_risk(signal(), at_limit, instrument(), limits())) is (
        RejectReason.DAILY_LOSS_LIMIT
    )
    assert isinstance(evaluate_risk(signal(), under_limit, instrument(), limits()), OrderPlan)


def test_order_rejected_when_daily_trade_limit_reached() -> None:
    fifth = risk_context(trades_today=4)
    sixth = risk_context(trades_today=5)

    assert isinstance(evaluate_risk(signal(), fifth, instrument(), limits()), OrderPlan)
    assert _reason(evaluate_risk(signal(), sixth, instrument(), limits())) is (
        RejectReason.DAILY_TRADE_LIMIT
    )


def test_order_rejected_when_symbol_already_has_a_position() -> None:
    context = risk_context(open_symbols={"BTCUSDT"})

    outcome = evaluate_risk(signal(symbol="BTCUSDT"), context, instrument(), limits())

    assert _reason(outcome) is RejectReason.POSITION_OPEN


def test_position_on_another_symbol_does_not_block() -> None:
    context = risk_context(open_symbols={"ETHUSDT"})

    outcome = evaluate_risk(signal(symbol="BTCUSDT"), context, instrument(), limits())

    assert isinstance(outcome, OrderPlan)


@pytest.mark.parametrize(
    ("side", "stop"), [(Side.BUY, 100), (Side.BUY, 101), (Side.SELL, 100), (Side.SELL, 99)]
)
def test_order_rejected_when_stop_on_wrong_side(side: Side, stop: int) -> None:
    target = 104 if side is Side.BUY else 96
    trade = signal(side=side, entry=100, stop_loss=stop, take_profit=target)

    outcome = evaluate_risk(trade, risk_context(), instrument(), limits())

    assert _reason(outcome) is RejectReason.INVALID_STOP


def test_order_rejected_when_size_below_min_qty() -> None:
    outcome = evaluate_risk(
        signal(), risk_context(), instrument(qty_step="1", min_qty="51"), limits()
    )

    assert _reason(outcome) is RejectReason.SIZE_BELOW_MINIMUM


CASCADE = [
    (
        risk_context(halted=True, equity=9000, trades_today=5, open_symbols={"BTCUSDT"}),
        RejectReason.HALTED,
    ),
    (
        risk_context(equity=9000, trades_today=5, open_symbols={"BTCUSDT"}),
        RejectReason.DAILY_LOSS_LIMIT,
    ),
    (risk_context(trades_today=5, open_symbols={"BTCUSDT"}), RejectReason.DAILY_TRADE_LIMIT),
    (risk_context(open_symbols={"BTCUSDT"}), RejectReason.POSITION_OPEN),
    (risk_context(), RejectReason.INVALID_STOP),
]


@pytest.mark.parametrize(("context", "expected"), CASCADE)
def test_checks_run_in_order_and_first_failure_wins(
    context: RiskContext, expected: RejectReason
) -> None:
    # Every row drops the first failing condition of the row above; the stop is always wrong.
    wrong_stop = signal(entry=100, stop_loss=101)

    outcome = evaluate_risk(wrong_stop, context, instrument(), limits())

    assert _reason(outcome) is expected


@pytest.mark.parametrize(
    ("side", "entry", "stop", "target", "what"),
    [
        (Side.BUY, 0, -2, 4, "entry"),
        (Side.SELL, 0, 2, -4, "entry"),
        (Side.BUY, "0.04", "0.03", "0.1", "stop"),
        (Side.BUY, 100, 98, 100, "target"),
        (Side.BUY, 100, 98, "100.05", "target"),
        (Side.BUY, 100, 98, 99, "target"),
        (Side.SELL, 100, 102, 100, "target"),
        (Side.SELL, 100, 102, "99.95", "target"),
        (Side.SELL, 100, 102, 101, "target"),
    ],
)
def test_order_rejected_when_levels_are_not_sendable(  # noqa: PLR0913, PLR0917 - one table row
    side: Side, entry: int | str, stop: int | str, target: int | str, what: str
) -> None:
    # Tick 0.1: a long stop of 0.03 rounds away to 0; a target within one tick rounds onto entry.
    trade = signal(side=side, entry=entry, stop_loss=stop, take_profit=target)

    outcome = evaluate_risk(trade, risk_context(), instrument(), limits())

    assert isinstance(outcome, Rejected)
    assert outcome.reason is RejectReason.INVALID_STOP
    assert outcome.detail.startswith(what)


def test_accepted_order_carries_rounded_levels_and_size() -> None:
    long = signal(entry="100.0", stop_loss="97.97", take_profit="104.07")

    free = limits(taker_fee="0", slippage="0")  # costs: test_sizing_costs
    outcome = evaluate_risk(long, risk_context(), instrument(), free)

    assert outcome == OrderPlan(
        symbol="BTCUSDT",
        side=Side.BUY,
        qty=Decimal("47.619"),  # 100 / 2.1, rounded down to 0.001
        leverage=3,
        entry_reference=Decimal("100.0"),
        stop_loss=Decimal("97.9"),
        take_profit=Decimal("104.0"),
        risk_amount=Decimal("99.9999"),  # 47.619 × 2.1
    )


@settings(max_examples=PROPERTY_EXAMPLES)
@given(
    equity=st.decimals(min_value=50, max_value=10**6, places=2),
    entry=st.decimals(min_value=1, max_value=10**5, places=2),
    stop_fraction=st.decimals(min_value="0.0001", max_value="0.5", places=4),
    step=st.sampled_from([Decimal("0.001"), Decimal("0.01"), Decimal("0.1"), Decimal(1)]),
    tick=st.sampled_from([Decimal("0.01"), Decimal("0.1"), Decimal("0.5")]),
    side=st.sampled_from(Side),
)
def test_loss_at_stop_never_exceeds_risk_per_trade(  # noqa: PLR0913, PLR0917 - hypothesis inputs
    equity: Decimal,
    entry: Decimal,
    stop_fraction: Decimal,
    step: Decimal,
    tick: Decimal,
    side: Side,
) -> None:
    distance = entry * stop_fraction
    stop = entry - distance if side is Side.BUY else entry + distance
    rules = instrument(tick_size=tick, qty_step=step, min_qty=step)
    risk_limits = limits()
    target = entry + 2 * distance if side is Side.BUY else entry - 2 * distance
    trade = signal(side=side, entry=entry, stop_loss=stop, take_profit=target)

    outcome = evaluate_risk(
        trade, risk_context(equity=equity, day_start_equity=equity), rules, risk_limits
    )

    if isinstance(outcome, OrderPlan):
        loss_at_stop = outcome.qty * abs(entry - outcome.stop_loss)
        assert loss_at_stop <= equity * risk_limits.risk_per_trade
        assert outcome.qty * entry <= equity * risk_limits.max_margin_fraction * outcome.leverage
        assert outcome.qty % step == 0
        assert outcome.stop_loss % tick == 0
    else:
        assert outcome.reason in {RejectReason.INVALID_STOP, RejectReason.SIZE_BELOW_MINIMUM}
