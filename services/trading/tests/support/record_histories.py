"""Record the replay histories of the `trading` workflows on a time-skipping server.

The real use cases and activities run over `FakeExchange` and an in-memory journal; only core
(approvals, notifications) is faked. Re-run only to ADD a history: a recorded one is never edited,
because replaying old runs is the whole point. Replace these with `make temporal-history` files
once the worker has run against the testnet.

    PYTHONPATH=libs/hub_common/tests/support \\
        uv run python services/trading/tests/support/record_histories.py <out dir>
"""

import asyncio
import sys
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from approval_probe import APPROVAL_ID, FakeCore
from builders import candles_from_closes, stored_signal
from fake_exchange import FakeExchange
from fake_starter import FakeKillSwitchStarter
from memory_trading import MemorySnapshots, MemoryTradingState
from ops_fakes import Notifier
from temporalio.client import WorkflowHandle
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker
from trade_fakes import SIGNAL

from hub_common.temporal.approval import SIGNAL as APPROVAL_SIGNAL
from hub_common.temporal.client import DATA_CONVERTER
from trading.adapters.temporal.activities import SignalDTO
from trading.adapters.temporal.ops_activities import ScanActivities, SyncActivities
from trading.adapters.temporal.ops_workflows import (
    KillSwitchWorkflow,
    NotifyWorkflow,
    ScanWorkflow,
    SyncWorkflow,
)
from trading.adapters.temporal.workflows import TradeInput, TradeWorkflow, trade_workflow_id
from trading.application.scan import ScanMarket
from trading.application.sync import SyncAccount
from trading.bootstrap import (
    approval_orphan_after,
    build_kill_switch_activities,
    build_trade_activities,
)
from trading.domain.journal import TradeStatus
from trading.domain.market import Candle, EntryOrder, Side, Signal
from trading.settings import TradingSettings

TASK_QUEUE: Final = "trading"
# Instead of `pid@hostname`, so a committed history does not name the machine it came from.
IDENTITY: Final = "history-capture"
NOW: Final = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)
SYMBOL: Final = SIGNAL.symbol
ENTRY: Final = Decimal(SIGNAL.entry)
DRIFTED: Final = ENTRY * Decimal("1.01")  # past the 0.3 % the recheck accepts
QTY: Final = Decimal("0.05")


@dataclass
class World:
    env: WorkflowEnvironment
    exchange: FakeExchange
    journal: MemoryTradingState
    core: FakeCore

    def worker(self, workflows: Sequence[type], activities: Sequence[Any]) -> Worker:
        return Worker(
            self.env.client,
            task_queue=TASK_QUEUE,
            workflows=workflows,
            activities=[*activities, *Notifier().activities(), *self.core.activities()],
            identity=IDENTITY,
        )

    def trade_activities(self) -> list[Callable[..., Any]]:
        return build_trade_activities(
            exchange=self.exchange,
            journal=self.journal,
            risk_state=self.journal,
            settings=TradingSettings(),
            clock=lambda: NOW,
        ).all()


async def _decide(world: World, *, status: str, price: Decimal) -> WorkflowHandle[Any, Any]:
    """Run `TradeWorkflow` up to the approval, move the price, then answer with `status`."""
    world.core.reads.append(status)
    async with world.worker([TradeWorkflow], world.trade_activities()):
        handle = await world.env.client.start_workflow(
            TradeWorkflow.run,
            TradeInput(signal=SIGNAL),
            id=trade_workflow_id(SIGNAL),
            task_queue=TASK_QUEUE,
        )
        await world.core.is_created.wait()
        world.exchange.set_price(SYMBOL, price)
        await handle.signal(APPROVAL_SIGNAL, APPROVAL_ID)
        await handle.result()
    return handle


async def trade_open(world: World) -> WorkflowHandle[Any, Any]:
    return await _decide(world, status="approved", price=ENTRY)


async def trade_declined(world: World) -> WorkflowHandle[Any, Any]:
    return await _decide(world, status="rejected", price=ENTRY)


async def trade_stale(world: World) -> WorkflowHandle[Any, Any]:
    return await _decide(world, status="approved", price=DRIFTED)


async def _open_position(world: World) -> None:
    signal = stored_signal(symbol=SYMBOL)
    trade_id = world.journal.seed(TradeStatus.OPEN, signal=signal, opened_at=NOW - timedelta(1))
    await world.exchange.place_entry(
        EntryOrder(
            symbol=SYMBOL,
            side=Side.BUY,
            qty=QTY,
            stop_loss=Decimal(SIGNAL.stop_loss),
            take_profit=Decimal(SIGNAL.take_profit),
            client_order_id=trade_id.hex,
        )
    )


async def _run_once(
    worker: Worker, start: Awaitable[WorkflowHandle[Any, Any]]
) -> WorkflowHandle[Any, Any]:
    async with worker:
        handle = await start
        await handle.result()
    return handle


async def kill_switch(world: World) -> WorkflowHandle[Any, Any]:
    await _open_position(world)
    world.journal.halted = True  # the API writes `halted` before it starts the workflow
    activities = build_kill_switch_activities(
        exchange=world.exchange, journal=world.journal, clock=lambda: NOW
    )
    halt_id = str(world.journal.halt_id)
    start = world.env.client.start_workflow(
        KillSwitchWorkflow.run,
        halt_id,
        id=f"trading.kill-switch.{halt_id}",
        task_queue=TASK_QUEUE,
    )
    workflows = [KillSwitchWorkflow, NotifyWorkflow]
    return await _run_once(world.worker(workflows, activities.all()), start)


@dataclass
class _AlwaysBuy:
    """A strategy that fires on the last closed candle, so the scan has a child to start."""

    name: str = "rsi_trend"
    required_candles: int = 5

    def evaluate(self, candles: Sequence[Candle]) -> Signal:
        dto: SignalDTO = replace(SIGNAL, candle_open_at=candles[-1].open_at)
        return dto.to_domain()


async def scan(world: World) -> WorkflowHandle[Any, Any]:
    world.exchange.seed_candles(SYMBOL, closed=candles_from_closes(range(100, 110)))
    world.journal.halted = True  # the child ends at the risk gate and leaves no timer behind
    market = ScanMarket(
        market=world.exchange, symbols=(SYMBOL,), strategies={"rsi_trend": _AlwaysBuy()}
    )
    activities = [*ScanActivities(market).all(), *world.trade_activities()]
    async with world.worker([ScanWorkflow, TradeWorkflow], activities):
        handle = await world.env.client.start_workflow(
            ScanWorkflow.run, id="trading.scan", task_queue=TASK_QUEUE
        )
        result = await handle.result()
        for child in result.started:
            await world.env.client.get_workflow_handle(child).result()
    return handle


async def sync_closed(world: World) -> WorkflowHandle[Any, Any]:
    await _open_position(world)
    world.exchange.hit_stop(SYMBOL)
    activities = SyncActivities(
        SyncAccount(
            exchange=world.exchange,
            journal=world.journal,
            snapshots=MemorySnapshots(),
            risk_state=world.journal,
            starter=FakeKillSwitchStarter(),
            clock=lambda: NOW,
            approval_orphan_after=approval_orphan_after(TradingSettings()),
        )
    )
    start = world.env.client.start_workflow(
        SyncWorkflow.run, id="trading.sync", task_queue=TASK_QUEUE
    )
    return await _run_once(world.worker([SyncWorkflow, NotifyWorkflow], activities.all()), start)


SCENARIOS: Final = {
    "trade_v1_open": trade_open,
    "trade_v1_declined": trade_declined,
    "trade_v1_stale": trade_stale,
    "kill_switch_v1": kill_switch,
    "scan_v1": scan,
    "sync_v1_closed": sync_closed,
}


async def record(name: str) -> str:
    env = await WorkflowEnvironment.start_time_skipping(
        data_converter=DATA_CONVERTER, identity=IDENTITY
    )
    try:
        exchange = FakeExchange(clock=lambda: NOW)
        exchange.set_price(SYMBOL, ENTRY)
        world = World(env, exchange, MemoryTradingState(), FakeCore())
        handle = await SCENARIOS[name](world)
        history = await handle.fetch_history()
    finally:
        await env.shutdown()
    return history.to_json() + "\n"


async def capture(names: Sequence[str]) -> dict[str, str]:
    return {name: await record(name) for name in names}


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    missing = [name for name in SCENARIOS if not (out / f"{name}.json").exists()]
    for name, history in asyncio.run(capture(missing)).items():
        (out / f"{name}.json").write_text(history, encoding="utf-8")
        sys.stdout.write(f"recorded {out / name}.json\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
