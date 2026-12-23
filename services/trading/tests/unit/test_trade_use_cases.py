"""Trade use cases with `FakeExchange` and an in-memory journal: every money decision, no I/O."""

import uuid
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from builders import limits
from fake_exchange import DEFAULT_RULES, FakeExchange
from memory_trading import MemoryTradingState

from hub_common.temporal.time import business_date
from trading.application.trade import (
    Accepted,
    CloseNow,
    NotPlaced,
    Outcome,
    PlaceEntry,
    PrepareTrade,
    RecheckAndSize,
    ReconcileOrder,
    RecordOutcome,
    Refused,
    ResolveLostEntry,
    RiskSources,
    VerifyStopLoss,
)
from trading.domain.errors import (
    ExchangeRejected,
    InvalidTransition,
    OrderNotFoundYet,
    OrderOutcomeUnknown,
    PositionNotVisible,
)
from trading.domain.journal import TradeStatus
from trading.domain.market import EntryOrder, PlacedOrder, Side, Signal
from trading.domain.risk import OrderPlan, RejectReason, RiskContext, evaluate_risk
from trading.domain.sizing import per_unit_risk
from trading.domain.trade import close_client_order_id, entry_client_order_id

SYMBOL = "BTCUSDT"
NOW = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)
ENTRY = Decimal(100000)
MAX_DRIFT = Decimal("0.003")
LIMITS = limits()

SIGNAL = Signal(
    symbol=SYMBOL,
    side=Side.BUY,
    strategy="rsi_trend",
    candle_open_at=datetime(2026, 12, 22, 2, 45, tzinfo=UTC),
    entry=ENTRY,
    stop_loss=Decimal(99000),
    take_profit=Decimal(102000),
)


def now() -> datetime:
    return NOW


@pytest.fixture
def exchange() -> FakeExchange:
    fake = FakeExchange()
    fake.set_price(SYMBOL, ENTRY)
    return fake


@pytest.fixture
def state() -> MemoryTradingState:
    return MemoryTradingState()


@pytest.fixture
def sources(exchange: FakeExchange, state: MemoryTradingState) -> RiskSources:
    return RiskSources(market=exchange, account=exchange, risk_state=state)


@pytest.fixture
def prepare(sources: RiskSources, state: MemoryTradingState) -> PrepareTrade:
    return PrepareTrade(sources=sources, journal=state, limits=LIMITS, clock=now)


@pytest.fixture
def recheck(sources: RiskSources, state: MemoryTradingState) -> RecheckAndSize:
    return RecheckAndSize(
        sources=sources, journal=state, limits=LIMITS, max_drift=MAX_DRIFT, clock=now
    )


@pytest.fixture
def place(exchange: FakeExchange, state: MemoryTradingState) -> PlaceEntry:
    return PlaceEntry(orders=exchange, journal=state, clock=now)


def expected_plan(entry: Decimal = ENTRY) -> OrderPlan:
    context = RiskContext(
        equity=Decimal(10000),
        day_start_equity=Decimal(10000),
        trades_today=0,
        open_symbols=frozenset(),
        halted=False,
    )
    plan = evaluate_risk(replace(SIGNAL, entry=entry), context, DEFAULT_RULES[SYMBOL], LIMITS)
    assert isinstance(plan, OrderPlan)
    return plan


async def accepted(prepare: PrepareTrade) -> Accepted:
    result = await prepare(SIGNAL)
    assert isinstance(result, Accepted)
    return result


# --- PrepareTrade -----------------------------------------------------------------------------


async def test_prepare_opens_a_trade_awaiting_approval_with_a_risk_event(
    prepare: PrepareTrade, state: MemoryTradingState
) -> None:
    result = await accepted(prepare)

    assert result.plan == expected_plan()
    assert state.status(result.trade_id) is TradeStatus.AWAITING_APPROVAL
    assert state.event_kinds(result.trade_id) == ["signal", "risk"]


async def test_prepare_records_a_risk_rejection_and_asks_nobody(
    prepare: PrepareTrade, state: MemoryTradingState
) -> None:
    state.halted = True

    result = await prepare(SIGNAL)

    assert isinstance(result, Refused)
    assert result.rejected.reason is RejectReason.HALTED
    assert result.trade_id is not None
    assert state.status(result.trade_id) is TradeStatus.REJECTED_BY_RISK


async def test_prepare_refuses_a_second_live_trade_on_the_pair(prepare: PrepareTrade) -> None:
    await accepted(prepare)
    later = replace(SIGNAL, strategy="breakout_retest")

    result = await prepare(later)

    assert isinstance(result, Refused)
    assert result.rejected.reason is RejectReason.POSITION_OPEN


async def test_prepare_refuses_a_pair_with_a_position_on_the_exchange(
    prepare: PrepareTrade, exchange: FakeExchange
) -> None:
    await exchange.place_entry(manual_entry())

    result = await prepare(SIGNAL)

    assert isinstance(result, Refused)
    assert result.rejected.reason is RejectReason.POSITION_OPEN


def manual_entry() -> EntryOrder:
    return EntryOrder(
        symbol=SYMBOL,
        side=Side.BUY,
        qty=Decimal("0.01"),
        stop_loss=Decimal(99000),
        take_profit=Decimal(102000),
        client_order_id="manual1",
    )


# --- RecheckAndSize ---------------------------------------------------------------------------


async def test_recheck_sizes_again_at_the_new_price(
    prepare: PrepareTrade, recheck: RecheckAndSize, exchange: FakeExchange
) -> None:
    trade = await accepted(prepare)
    exchange.set_price(SYMBOL, Decimal(100200))  # +0.2 %, inside the 0.3 % drift

    result = await recheck(trade.trade_id, SIGNAL)

    assert isinstance(result, Accepted)
    assert result.plan == expected_plan(Decimal(100200))


async def test_recheck_never_sends_more_than_the_approved_qty(
    prepare: PrepareTrade, recheck: RecheckAndSize
) -> None:
    trade = await accepted(prepare)
    approved = Decimal("0.03")  # below what the new price would size to
    fresh = expected_plan()
    assert fresh.qty > approved

    result = await recheck(trade.trade_id, SIGNAL, approved_qty=approved)

    assert isinstance(result, Accepted)
    assert result.plan.qty == approved
    assert result.plan.risk_amount == approved * per_unit_risk(ENTRY, fresh.stop_loss, LIMITS)


async def test_recheck_keeps_a_smaller_fresh_qty_than_the_approved_one(
    prepare: PrepareTrade, recheck: RecheckAndSize
) -> None:
    trade = await accepted(prepare)

    result = await recheck(trade.trade_id, SIGNAL, approved_qty=Decimal(1))

    assert isinstance(result, Accepted)
    assert result.plan == expected_plan()


async def test_recheck_retried_after_its_rejection_committed_returns_the_same_end(
    prepare: PrepareTrade, recheck: RecheckAndSize, exchange: FakeExchange
) -> None:
    trade = await accepted(prepare)
    exchange.set_price(SYMBOL, Decimal(100400))  # stale
    await recheck(trade.trade_id, SIGNAL)  # committed, then the answer was lost

    retried = await recheck(trade.trade_id, SIGNAL)

    assert isinstance(retried, Refused)
    assert retried.status is TradeStatus.CANCELLED_STALE


async def test_recheck_writes_approval_and_recheck_events(
    prepare: PrepareTrade, recheck: RecheckAndSize, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)

    await recheck(trade.trade_id, SIGNAL)

    assert state.event_kinds(trade.trade_id)[-2:] == ["approval", "recheck"]
    assert state.status(trade.trade_id) is TradeStatus.AWAITING_APPROVAL


async def test_recheck_cancels_stale_when_price_drifted_too_far(
    prepare: PrepareTrade,
    recheck: RecheckAndSize,
    exchange: FakeExchange,
    state: MemoryTradingState,
) -> None:
    trade = await accepted(prepare)
    exchange.set_price(SYMBOL, Decimal(100400))  # +0.4 %

    result = await recheck(trade.trade_id, SIGNAL)

    assert isinstance(result, Refused)
    assert (result.status, result.rejected.reason) == (
        TradeStatus.CANCELLED_STALE,
        RejectReason.STALE_PRICE,
    )
    assert state.status(trade.trade_id) is TradeStatus.CANCELLED_STALE


async def test_recheck_cancels_stale_when_price_crossed_the_stop(
    prepare: PrepareTrade, recheck: RecheckAndSize, exchange: FakeExchange
) -> None:
    trade = await accepted(prepare)
    exchange.set_price(SYMBOL, Decimal(98900))

    result = await recheck(trade.trade_id, SIGNAL)

    assert isinstance(result, Refused)
    assert result.rejected.reason is RejectReason.STOP_ALREADY_HIT


async def test_recheck_rejects_when_halted_while_waiting(
    prepare: PrepareTrade, recheck: RecheckAndSize, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)
    state.halted = True

    result = await recheck(trade.trade_id, SIGNAL)

    assert isinstance(result, Refused)
    assert (result.status, result.rejected.reason) == (
        TradeStatus.REJECTED_BY_RISK,
        RejectReason.HALTED,
    )
    assert state.status(trade.trade_id) is TradeStatus.REJECTED_BY_RISK


async def test_recheck_rejects_when_daily_loss_was_hit_while_waiting(
    prepare: PrepareTrade, recheck: RecheckAndSize, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)
    state.day_start_equity = Decimal(10400)  # equity 10000 is now a 3.8 % loss

    result = await recheck(trade.trade_id, SIGNAL)

    assert isinstance(result, Refused)
    assert result.rejected.reason is RejectReason.DAILY_LOSS_LIMIT
    assert result.status is TradeStatus.REJECTED_BY_RISK


async def test_recheck_rejects_when_daily_trade_limit_was_hit_while_waiting(
    prepare: PrepareTrade, recheck: RecheckAndSize, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)
    state.placed_today = LIMITS.max_trades_per_day

    result = await recheck(trade.trade_id, SIGNAL)

    assert isinstance(result, Refused)
    assert result.rejected.reason is RejectReason.DAILY_TRADE_LIMIT


# --- PlaceEntry -------------------------------------------------------------------------------


async def test_place_moves_to_placing_and_sends_one_order_with_its_stop(
    prepare: PrepareTrade, place: PlaceEntry, exchange: FakeExchange, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)

    result = await place(trade.trade_id, trade.plan)

    assert isinstance(result, PlacedOrder)
    assert result.client_order_id == entry_client_order_id(trade.trade_id)
    position = (await exchange.positions())[0]
    assert (position.size, position.stop_loss) == (trade.plan.qty, trade.plan.stop_loss)
    assert state.status(trade.trade_id) is TradeStatus.PLACING
    assert state.trades[trade.trade_id].fields["client_order_id"] == trade.trade_id.hex


async def test_place_while_halted_rejects_by_risk_and_sends_nothing(
    prepare: PrepareTrade, place: PlaceEntry, exchange: FakeExchange, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)
    state.halted = True

    result = await place(trade.trade_id, trade.plan)

    assert result == NotPlaced(status=TradeStatus.REJECTED_BY_RISK, reason="halted")
    assert await exchange.positions() == []
    assert state.status(trade.trade_id) is TradeStatus.REJECTED_BY_RISK


async def test_place_rejected_by_exchange_marks_failed(
    prepare: PrepareTrade, place: PlaceEntry, exchange: FakeExchange, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)
    exchange.fail_next_place(with_=ExchangeRejected, code="51008")

    result = await place(trade.trade_id, trade.plan)

    assert isinstance(result, NotPlaced)
    assert result.status is TradeStatus.FAILED
    assert state.status(trade.trade_id) is TradeStatus.FAILED


async def test_place_with_unknown_outcome_raises_and_stays_placing(
    prepare: PrepareTrade, place: PlaceEntry, exchange: FakeExchange, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)
    exchange.fail_next_place(with_=OrderOutcomeUnknown, after_accept=True)

    with pytest.raises(OrderOutcomeUnknown):
        await place(trade.trade_id, trade.plan)

    assert state.status(trade.trade_id) is TradeStatus.PLACING


async def test_place_called_twice_never_sends_a_second_order(
    prepare: PrepareTrade, place: PlaceEntry, exchange: FakeExchange
) -> None:
    trade = await accepted(prepare)
    exchange.fail_next_place(with_=OrderOutcomeUnknown, after_accept=True)
    with pytest.raises(OrderOutcomeUnknown):
        await place(trade.trade_id, trade.plan)
    sent = dict(exchange._orders)

    with pytest.raises(InvalidTransition):
        await place(trade.trade_id, trade.plan)

    assert exchange._orders == sent


# --- ReconcileOrder, VerifyStopLoss, CloseNow, RecordOutcome ------------------------------------


async def test_reconcile_finds_an_order_that_landed(
    prepare: PrepareTrade, place: PlaceEntry, exchange: FakeExchange
) -> None:
    trade = await accepted(prepare)
    exchange.fail_next_place(with_=OrderOutcomeUnknown, after_accept=True)
    with pytest.raises(OrderOutcomeUnknown):
        await place(trade.trade_id, trade.plan)

    found = await ReconcileOrder(orders=exchange)(SYMBOL, entry_client_order_id(trade.trade_id))

    assert found.status == "filled"


async def test_reconcile_raises_while_the_order_is_not_found(exchange: FakeExchange) -> None:
    with pytest.raises(OrderNotFoundYet):
        await ReconcileOrder(orders=exchange)(SYMBOL, uuid.uuid4().hex)


async def test_verify_accepts_a_position_with_the_planned_stop(
    prepare: PrepareTrade, place: PlaceEntry, exchange: FakeExchange
) -> None:
    trade = await accepted(prepare)
    await place(trade.trade_id, trade.plan)

    assert await VerifyStopLoss(account=exchange)(trade.plan) is True


async def test_verify_refuses_a_position_without_stop(
    prepare: PrepareTrade, place: PlaceEntry, exchange: FakeExchange
) -> None:
    trade = await accepted(prepare)
    exchange.drop_stop_loss_on_next_fill()
    await place(trade.trade_id, trade.plan)

    assert await VerifyStopLoss(account=exchange)(trade.plan) is False


async def test_verify_refuses_a_stop_other_than_planned(
    prepare: PrepareTrade, place: PlaceEntry, exchange: FakeExchange
) -> None:
    trade = await accepted(prepare)
    await place(trade.trade_id, trade.plan)
    moved = replace(trade.plan, stop_loss=trade.plan.stop_loss - 1)

    assert await VerifyStopLoss(account=exchange)(moved) is False


async def test_verify_raises_while_no_position_is_visible(exchange: FakeExchange) -> None:
    with pytest.raises(PositionNotVisible):
        await VerifyStopLoss(account=exchange)(expected_plan())


async def test_close_now_closes_with_the_x_client_order_id(
    prepare: PrepareTrade, place: PlaceEntry, exchange: FakeExchange
) -> None:
    trade = await accepted(prepare)
    await place(trade.trade_id, trade.plan)

    closed = await CloseNow(orders=exchange)(trade.trade_id, SYMBOL)

    assert closed is not None
    assert closed.client_order_id == close_client_order_id(trade.trade_id)
    assert await exchange.positions() == []


async def test_close_now_without_position_returns_none(exchange: FakeExchange) -> None:
    assert await CloseNow(orders=exchange)(uuid.uuid4(), SYMBOL) is None


async def test_record_outcome_moves_the_trade_and_writes_the_event(
    prepare: PrepareTrade, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)

    await RecordOutcome(journal=state, clock=now)(
        trade.trade_id,
        Outcome(to=TradeStatus.DECLINED, event="approval", detail={"outcome": "rejected"}),
    )

    assert state.status(trade.trade_id) is TradeStatus.DECLINED
    assert state.event_kinds(trade.trade_id)[-1] == "approval"


# --- Fix round 1: lost entries, dead orders, idempotent outcomes --------------------------------


async def test_lost_entry_never_sent_is_cancelled_not_unknown(
    prepare: PrepareTrade, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)  # `placing` never committed

    status = await ResolveLostEntry(journal=state, clock=now)(trade.trade_id, "order_not_found")

    assert status is TradeStatus.CANCELLED_STALE
    assert state.status(trade.trade_id) is TradeStatus.CANCELLED_STALE
    assert state.trades[trade.trade_id].reject_reason == "order_not_sent"


async def test_lost_entry_after_placing_is_unknown(
    prepare: PrepareTrade, place: PlaceEntry, exchange: FakeExchange, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)
    exchange.fail_next_place(with_=OrderOutcomeUnknown)
    with pytest.raises(OrderOutcomeUnknown):
        await place(trade.trade_id, trade.plan)

    status = await ResolveLostEntry(journal=state, clock=now)(trade.trade_id, "order_not_found")

    assert status is TradeStatus.UNKNOWN
    assert state.status(trade.trade_id) is TradeStatus.UNKNOWN


async def test_lost_entry_resolved_twice_keeps_the_first_answer(
    prepare: PrepareTrade, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)
    resolve = ResolveLostEntry(journal=state, clock=now)
    await resolve(trade.trade_id, "order_not_found")

    assert await resolve(trade.trade_id, "order_not_found") is TradeStatus.CANCELLED_STALE


async def test_cancelled_unsent_trade_fences_off_a_late_place_call(
    prepare: PrepareTrade, place: PlaceEntry, exchange: FakeExchange, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)
    await ResolveLostEntry(journal=state, clock=now)(trade.trade_id, "order_not_found")

    with pytest.raises(InvalidTransition):
        await place(trade.trade_id, trade.plan)  # a zombie activity waking up late

    assert exchange._orders == {}


async def test_place_answered_with_a_dead_unfilled_order_marks_failed(
    prepare: PrepareTrade, place: PlaceEntry, exchange: FakeExchange, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)
    exchange.answer_next_place_with_status("rejected")

    result = await place(trade.trade_id, trade.plan)

    assert isinstance(result, NotPlaced)
    assert (result.status, result.reason) == (TradeStatus.FAILED, "order_rejected")
    assert state.status(trade.trade_id) is TradeStatus.FAILED


async def test_record_outcome_retried_after_commit_is_a_no_op(
    prepare: PrepareTrade, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)
    record = RecordOutcome(journal=state, clock=now)
    declined = Outcome(to=TradeStatus.DECLINED, event="approval", detail={})
    await record(trade.trade_id, declined)

    await record(trade.trade_id, declined)  # the activity retried after its commit

    assert state.event_kinds(trade.trade_id).count("approval") == 1


async def test_record_outcome_still_refuses_a_different_move(
    prepare: PrepareTrade, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)
    record = RecordOutcome(journal=state, clock=now)
    await record(trade.trade_id, Outcome(to=TradeStatus.DECLINED, event="approval"))

    with pytest.raises(InvalidTransition):
        await record(trade.trade_id, Outcome(to=TradeStatus.OPEN, event="stop_loss_verified"))


# --- code review C4, C9 -------------------------------------------------------------------------
async def test_prepare_counts_a_loss_made_before_the_first_signal_of_the_day(
    prepare: PrepareTrade, state: MemoryTradingState, exchange: FakeExchange
) -> None:
    await state.record_day_start(day=business_date(NOW), equity=exchange.cash)  # the midnight sync
    exchange.cash = Decimal(9500)

    result = await prepare(SIGNAL)

    assert isinstance(result, Refused)
    assert result.rejected.reason is RejectReason.DAILY_LOSS_LIMIT


async def test_prepare_retried_into_a_rejection_frees_the_pair(
    prepare: PrepareTrade, state: MemoryTradingState
) -> None:
    trade = await accepted(prepare)  # committed, then the activity failed and is retried
    state.placed_today = LIMITS.max_trades_per_day

    result = await prepare(SIGNAL)

    assert isinstance(result, Refused)
    assert result.trade_id == trade.trade_id
    assert await state.live_trades() == []
