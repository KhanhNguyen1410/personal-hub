"""A real `TradeWorkflow` and a real `KillSwitchWorkflow` over one `FakeExchange` and one journal.

The kill switch starts while the trade workflow is looking up its lost entry (the hook fires inside
`find_order`), which is the one moment both want the same trade. The hook only HALTS (as the API
does) and STARTS the kill workflow; it never waits for it, so no activity blocks on a workflow.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from approval_probe import FakeCore
from exchange_probe import ExchangeProbe
from fake_exchange import FakeExchange
from fake_starter import FakeKillSwitchStarter
from memory_trading import MemorySnapshots, MemoryTradingState
from ops_fakes import Notifier, finish
from temporalio.client import WorkflowHandle
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker
from trade_fakes import SIGNAL

from trading.adapters.temporal.ops_workflows import (
    KillSwitchResult,
    KillSwitchWorkflow,
    NotifyWorkflow,
)
from trading.adapters.temporal.workflows import TradeInput, TradeWorkflow
from trading.application.sync import SyncAccount
from trading.bootstrap import (
    approval_orphan_after,
    build_kill_switch_activities,
    build_trade_activities,
)
from trading.domain.errors import OrderOutcomeUnknown
from trading.domain.journal import TradeStatus
from trading.settings import TradingSettings

NOW = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)
TASK_QUEUE = "test-trade-during-kill"


@dataclass(frozen=True, slots=True, kw_only=True)
class Outcome:
    place_calls: int
    workflow_status: str  # what TradeWorkflow ended with
    trade_status: TradeStatus  # the journal, after one sync
    positions: list[object]
    kill_clean: bool
    critical_titles: list[str]


async def run_trade_during_kill(env: WorkflowEnvironment) -> Outcome:
    exchange = FakeExchange(clock=lambda: NOW)
    exchange.set_price(SIGNAL.symbol, Decimal(SIGNAL.entry))
    probe = ExchangeProbe(exchange)
    journal = MemoryTradingState()
    notifier, core = Notifier(), FakeCore()
    core.expire_status = "approved"
    trade = build_trade_activities(
        exchange=probe,
        journal=journal,
        risk_state=journal,
        settings=TradingSettings(),
        clock=lambda: NOW,
    )
    kill = build_kill_switch_activities(exchange=probe, journal=journal, clock=lambda: NOW)
    kills: list[WorkflowHandle[KillSwitchWorkflow, KillSwitchResult]] = []

    async def halt_and_start_kill() -> None:
        if kills:
            return
        probe.on_find = None
        journal.halted = True  # the API writes `halted` first
        kills.append(
            await env.client.start_workflow(
                KillSwitchWorkflow.run,
                str(journal.halt_id),
                id=f"test.kill-during-trade.{uuid.uuid4()}",
                task_queue=TASK_QUEUE,
            )
        )

    probe.on_find = halt_and_start_kill
    exchange.fail_next_place(with_=OrderOutcomeUnknown, after_accept=True)  # lost answer
    async with Worker(
        env.client,
        task_queue=TASK_QUEUE,
        workflows=[TradeWorkflow, KillSwitchWorkflow, NotifyWorkflow],
        activities=[*trade.all(), *kill.all(), *notifier.activities(), *core.activities()],
    ):
        result = await env.client.execute_workflow(
            TradeWorkflow.run,
            TradeInput(signal=SIGNAL),
            id=f"test.trade-during-kill.{uuid.uuid4()}",
            task_queue=TASK_QUEUE,
        )
        kill_result = await finish(env, kills[0])
    sync = SyncAccount(
        exchange=probe,
        journal=journal,
        snapshots=MemorySnapshots(),
        risk_state=journal,
        starter=FakeKillSwitchStarter(),
        clock=lambda: NOW,
        approval_orphan_after=approval_orphan_after(TradingSettings()),
    )
    await sync()
    (trade_id,) = journal.trades
    return Outcome(
        place_calls=probe.calls["place_entry"],
        workflow_status=result.status,
        trade_status=journal.status(trade_id),
        positions=list(await exchange.positions()),
        kill_clean=kill_result.clean,
        critical_titles=[n.title for n in notifier.sent if n.severity == "critical"],
    )
