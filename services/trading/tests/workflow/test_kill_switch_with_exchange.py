"""`KillSwitchWorkflow` with the real activities, `FakeExchange` and an in-memory journal.

Carried item (a): symbols with a live trade (`placing`, `unknown`, `open`) OR a position are closed
after `cancel_all`; trades are marked accordingly; no entry is ever placed.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from builders import stored_signal
from exchange_probe import ExchangeProbe
from fake_exchange import FakeExchange
from memory_trading import MemoryTradingState
from ops_fakes import Notifier, finish
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from trading.adapters.temporal.ops_activities import KillSwitchActivities
from trading.adapters.temporal.ops_workflows import (
    KillSwitchResult,
    KillSwitchWorkflow,
    NotifyWorkflow,
)
from trading.application.kill_switch import (
    CancelAllOrders,
    CloseForKill,
    KillSwitchUseCases,
    ScanKillState,
    SettleKilledTrades,
)
from trading.application.sync import PLACING_ORPHAN_AFTER
from trading.application.trade import ReconcileOrder
from trading.domain.journal import TradeStatus
from trading.domain.market import EntryOrder, PlacedOrder, Side
from trading.domain.trade import entry_client_order_id

pytestmark = pytest.mark.asyncio(loop_scope="session")

TASK_QUEUE = "test-kill-switch-exchange"
HALT_ID = uuid.UUID("0123456789abcdef0123456789abcdef")
BTC = "BTCUSDT"
ETH = "ETHUSDT"
NOW = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)
S = TradeStatus
OLD = PLACING_ORPHAN_AFTER + timedelta(seconds=1)
YOUNG = PLACING_ORPHAN_AFTER - timedelta(seconds=1)


def entry(symbol: str, trade_id: uuid.UUID) -> EntryOrder:
    return EntryOrder(
        symbol=symbol,
        side=Side.BUY,
        qty=Decimal("0.05"),
        stop_loss=Decimal(90),
        take_profit=Decimal(200),
        client_order_id=entry_client_order_id(trade_id),
    )


class Rig:
    def __init__(self, env: WorkflowEnvironment) -> None:
        self.env = env
        self.exchange = FakeExchange(clock=lambda: NOW)
        for symbol in (BTC, ETH):
            self.exchange.set_price(symbol, Decimal(100))
        self.probe = ExchangeProbe(self.exchange)
        self.journal = MemoryTradingState()
        self.notifier = Notifier()

    def trade(self, status: TradeStatus, symbol: str = BTC, *, age: timedelta = OLD) -> uuid.UUID:
        client_id = uuid.uuid4()
        return self.journal.seed(
            status,
            signal=stored_signal(symbol=symbol),
            client_order_id=entry_client_order_id(client_id),
            opened_at=NOW - age,
        )

    async def land(self, trade_id: uuid.UUID, symbol: str = BTC) -> None:
        refs = await self.journal.live_trades()
        ref = next(r for r in refs if r.id == trade_id)
        assert ref.client_order_id is not None
        await self.exchange.place_entry(entry(symbol, uuid.UUID(ref.client_order_id)))

    async def run(self) -> KillSwitchResult:
        activities = KillSwitchActivities(
            KillSwitchUseCases(
                cancel=CancelAllOrders(orders=self.probe),
                scan=ScanKillState(exchange=self.probe, journal=self.journal),
                close=CloseForKill(orders=self.probe),
                reconcile=ReconcileOrder(orders=self.probe),
                settle=SettleKilledTrades(
                    orders=self.probe, journal=self.journal, clock=lambda: NOW
                ),
            )
        )
        async with Worker(
            self.env.client,
            task_queue=TASK_QUEUE,
            workflows=[KillSwitchWorkflow, NotifyWorkflow],
            activities=[
                activities.cancel_all,
                activities.scan,
                activities.close,
                activities.reconcile_close,
                activities.settle,
                *self.notifier.activities(),
            ],
        ):
            handle = await self.env.client.start_workflow(
                KillSwitchWorkflow.run,
                str(HALT_ID),
                id=f"test.kill-e2e.{uuid.uuid4()}",
                task_queue=TASK_QUEUE,
            )
            return await finish(self.env, handle)


@pytest_asyncio.fixture(loop_scope="session")
async def rig(time_skipping_env: WorkflowEnvironment) -> AsyncIterator[Rig]:
    yield Rig(time_skipping_env)


async def test_kill_switch_closes_the_position_of_a_trade_that_was_placing_when_it_started(
    rig: Rig,
) -> None:
    trade_id = rig.trade(S.PLACING)

    async def entry_lands_late() -> None:
        rig.probe.after_cancel_all = None  # once: the final cancel_all must not land it again
        await rig.land(trade_id)

    rig.probe.after_cancel_all = entry_lands_late  # in flight: it lands after the cancel

    result = await rig.run()

    assert (result.closed, result.clean) == ([BTC], True)
    assert await rig.exchange.positions() == []
    assert rig.journal.status(trade_id) is S.OPEN  # the sync books its close with the pnl
    sent = rig.probe.closes[0]
    assert sent[0] == BTC
    assert sent[1].startswith("k" + HALT_ID.hex[:12])
    assert sent[1].endswith("BTCUSDT1")
    assert rig.probe.calls["place_entry"] == 0


async def test_kill_switch_closes_the_position_of_an_unknown_trade_and_leaves_it_for_a_human(
    rig: Rig,
) -> None:
    trade_id = rig.trade(S.UNKNOWN, ETH)
    await rig.exchange.place_entry(entry(ETH, uuid.uuid4()))

    result = await rig.run()

    assert (result.closed, result.clean) == ([ETH], True)
    assert await rig.exchange.positions() == []
    assert rig.journal.status(trade_id) is S.UNKNOWN


async def test_kill_switch_closes_a_position_no_trade_knows_about(rig: Rig) -> None:
    await rig.exchange.place_entry(entry(BTC, uuid.uuid4()))  # opened by hand on the exchange

    result = await rig.run()

    assert (result.closed, result.clean) == ([BTC], True)


async def test_kill_switch_with_a_placing_trade_the_exchange_never_hears_of_is_not_clean(
    rig: Rig,
) -> None:
    trade_id = rig.trade(S.PLACING)

    result = await rig.run()

    assert result.clean is False
    assert rig.journal.status(trade_id) is S.PLACING  # the sync's orphan sweep decides it
    assert "critical" in rig.notifier.severities()
    assert rig.probe.calls["place_entry"] == 0


async def test_kill_switch_marks_a_placing_trade_failed_when_its_order_died(rig: Rig) -> None:
    trade_id = rig.trade(S.PLACING)
    rig.exchange.answer_next_place_with_status("rejected")
    await rig.land(trade_id)

    result = await rig.run()

    assert result.clean is True
    assert rig.journal.status(trade_id) is S.FAILED


async def test_kill_switch_never_places_an_entry_whatever_the_state(rig: Rig) -> None:
    open_id = rig.trade(S.OPEN)
    await rig.land(open_id)
    rig.trade(S.PLACING, ETH)
    rig.trade(S.UNKNOWN, ETH)

    await rig.run()

    assert rig.probe.calls["place_entry"] == 0


async def test_kill_with_a_young_placing_trade_closes_its_position_but_leaves_the_trade_alone(
    rig: Rig,
) -> None:
    # Its TradeWorkflow is still running and is the only writer; the kill switch closes the
    # position (money first) and reports not clean until that workflow or the sync sweep settles.
    trade_id = rig.trade(S.PLACING, age=YOUNG)
    await rig.land(trade_id)

    result = await rig.run()

    assert await rig.exchange.positions() == []
    assert rig.journal.status(trade_id) is S.PLACING
    assert (result.closed, result.clean) == ([BTC], False)


async def test_a_second_run_for_the_same_halt_sends_close_ids_the_first_did_not(rig: Rig) -> None:
    await rig.exchange.place_entry(entry(BTC, uuid.uuid4()))
    await rig.run()
    first = {close_id for _, close_id in rig.probe.closes}
    rig.exchange.set_price(BTC, Decimal(100))
    await rig.exchange.place_entry(entry(BTC, uuid.uuid4()))  # a late entry appeared meanwhile

    await rig.run()

    second = {close_id for _, close_id in rig.probe.closes} - first
    assert second
    assert await rig.exchange.positions() == []


async def test_kill_during_a_reconciling_trade_workflow_leaves_a_closed_trade_and_no_alarm(
    time_skipping_env: WorkflowEnvironment,
) -> None:
    # Real TradeWorkflow, answer of place_entry lost; the kill switch runs while it reconciles and
    # closes the position the trade just opened: it must not end `unknown` (blocks release).
    from trade_support import run_trade_during_kill  # noqa: PLC0415

    outcome = await run_trade_during_kill(time_skipping_env)

    assert outcome.place_calls == 1
    assert outcome.workflow_status == "open"
    assert outcome.trade_status is TradeStatus.CLOSED  # one sync books it from closed_pnl
    assert outcome.positions == []
    assert outcome.kill_clean is True
    assert outcome.critical_titles == []


async def test_an_entry_that_lands_after_the_last_scan_keeps_its_stop_loss(rig: Rig) -> None:
    # Code review C8: the final cancel_all must not strip the stop of a position nobody closed.
    trade_id = rig.trade(S.PLACING, age=YOUNG)
    cancel_calls = 0
    inner_cancel = rig.probe.cancel_all

    async def lands_before_the_last_sweep() -> int:
        nonlocal cancel_calls
        cancel_calls += 1
        if cancel_calls == 2:
            await rig.land(trade_id)
        return await inner_cancel()

    rig.probe.cancel_all = lands_before_the_last_sweep  # type: ignore[method-assign]

    result = await rig.run()

    [position] = await rig.exchange.positions()
    assert position.stop_loss == Decimal(90)
    assert result.clean is False


async def test_a_position_the_kill_could_not_close_keeps_its_stop_loss(rig: Rig) -> None:
    # The FIRST cancel_all matters as much as the last one.
    await rig.exchange.place_entry(entry(BTC, uuid.uuid4()))
    rig.probe.close_answer = PlacedOrder(
        client_order_id="dead",
        exchange_order_id="dead",
        status="cancelled",
        filled_qty=Decimal(0),
        avg_price=None,
    )

    result = await rig.run()

    [position] = await rig.exchange.positions()
    assert position.stop_loss == Decimal(90)
    assert result.clean is False
