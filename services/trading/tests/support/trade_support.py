"""A real `TradeWorkflow` and a real `KillSwitchWorkflow` over one `FakeExchange` and one journal.

The kill switch starts while the trade workflow is looking up its lost entry (the hook fires inside
`find_order`), which is the one moment both want the same trade.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from approval_probe import FakeCore
from exchange_probe import ExchangeProbe
from fake_exchange import FakeExchange
from memory_trading import MemoryTradingState
from ops_fakes import Notifier
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker
from trade_fakes import SIGNAL

from trading.adapters.temporal.ops_workflows import KillSwitchResult, KillSwitchWorkflow
from trading.adapters.temporal.workflows import TradeInput, TradeWorkflow
from trading.bootstrap import build_kill_switch_activities, build_trade_activities
from trading.domain.errors import OrderOutcomeUnknown
from trading.settings import TradingSettings

NOW = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)
TASK_QUEUE = "test-trade-during-kill"


@dataclass(frozen=True, slots=True, kw_only=True)
class Outcome:
    place_calls: int
    trade_status: str
    positions: list[object]
    kill_clean: bool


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
    kill_result: list[KillSwitchResult] = []

    async def kill_now() -> None:
        if kill_result:
            return
        probe.on_find = None
        kill_result.append(
            await env.client.execute_workflow(
                KillSwitchWorkflow.run,
                str(uuid.uuid4()),
                id=f"test.kill-during-trade.{uuid.uuid4()}",
                task_queue=TASK_QUEUE,
            )
        )

    probe.on_find = kill_now
    exchange.fail_next_place(with_=OrderOutcomeUnknown, after_accept=True)  # lost answer
    async with Worker(
        env.client,
        task_queue=TASK_QUEUE,
        workflows=[TradeWorkflow, KillSwitchWorkflow],
        activities=[*trade.all(), *kill.all(), *notifier.activities(), *core.activities()],
    ):
        result = await env.client.execute_workflow(
            TradeWorkflow.run,
            TradeInput(signal=SIGNAL),
            id=f"test.trade-during-kill.{uuid.uuid4()}",
            task_queue=TASK_QUEUE,
        )
    return Outcome(
        place_calls=probe.calls["place_entry"],
        trade_status=result.status,
        positions=list(await exchange.positions()),
        kill_clean=kill_result[0].clean if kill_result else False,
    )
