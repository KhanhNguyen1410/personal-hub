"""`TradeWorkflow` on the paper account in Postgres; only core and the public prices are fakes."""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import pytest_asyncio
from approval_probe import FakeCore
from ops_fakes import Notifier, finish
from paper_world import BTC, ETH, LONG, SHORT, PaperWorld
from sqlalchemy.ext.asyncio import AsyncEngine
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker
from testcontainers.core.container import DockerContainer
from trade_fakes import SIGNAL
from trading_db import reset_trading_tables

from hub_common.db import DatabaseSettings, create_database_engine
from hub_tools.testing.service_db import migrated_service_database
from trading.adapters.db.trades import SqlTradeJournal, SqlTradeReader
from trading.adapters.temporal.activities import SignalDTO
from trading.adapters.temporal.ops_workflows import KillSwitchWorkflow, NotifyWorkflow
from trading.adapters.temporal.workflows import TradeInput, TradeResult, TradeWorkflow
from trading.application.paper import PaperExchange
from trading.bootstrap import build_kill_switch_activities, trade_activities
from trading.domain.journal import TradeStatus
from trading.domain.market import EntryOrder, PlacedOrder
from trading.settings import TradingSettings

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="session")]

TASK_QUEUE = "test-paper-e2e"
MIGRATIONS_DIR = Path(__file__).parents[2] / "migrations"
LONG_SIGNAL = replace(SIGNAL, entry="100", stop_loss="99", take_profit="102")
SHORT_SIGNAL = replace(LONG_SIGNAL, side="sell", stop_loss="101", take_profit="98")


@pytest.fixture
def migrated_database(postgres: DockerContainer) -> DatabaseSettings:
    return migrated_service_database("trading", postgres, MIGRATIONS_DIR)


@pytest_asyncio.fixture(loop_scope="session")
async def engine(migrated_database: DatabaseSettings) -> AsyncIterator[AsyncEngine]:
    engine = create_database_engine(migrated_database)
    await reset_trading_tables(engine)
    yield engine
    await engine.dispose()


@pytest.fixture
def world(engine: AsyncEngine) -> PaperWorld:
    return PaperWorld(engine)


@dataclass(frozen=True, slots=True, kw_only=True)
class StoppedAtOnce(PaperExchange):
    """The first minute after the entry already touches the stop, before anyone verifies it."""

    world: PaperWorld

    async def place_entry(self, order: EntryOrder) -> PlacedOrder:
        placed = await PaperExchange.place_entry(self, order)
        self.world.minutes(order.symbol, 4, touch=(1, str(order.stop_loss)))
        return placed


async def trade(
    env: WorkflowEnvironment, world: PaperWorld, exchange: PaperExchange, signal: SignalDTO
) -> TradeResult:
    core = FakeCore()
    core.expire_status = "approved"
    activities = trade_activities(
        exchange=exchange, engine=world.engine, settings=TradingSettings(), clock=lambda: world.now
    )
    async with Worker(
        env.client,
        task_queue=TASK_QUEUE,
        workflows=[TradeWorkflow],
        activities=[*activities.all(), *Notifier().activities(), *core.activities()],
    ):
        return await env.client.execute_workflow(
            TradeWorkflow.run,
            TradeInput(signal=signal),
            id=f"test.paper-e2e.{uuid.uuid4()}",
            task_queue=TASK_QUEUE,
        )


@pytest.mark.parametrize("signal", [LONG_SIGNAL, SHORT_SIGNAL], ids=["long", "short"])
async def test_an_approved_signal_is_an_open_paper_position_until_a_minute_touches_the_target(
    time_skipping_env: WorkflowEnvironment, world: PaperWorld, signal: SignalDTO
) -> None:
    result = await trade(time_skipping_env, world, world.exchange(), signal)

    assert result.status == "open"
    [held] = await world.exchange().positions()
    assert (held.side.value, str(held.stop_loss)) == (signal.side, signal.stop_loss)

    world.minutes(BTC, 5, touch=(3, signal.take_profit))
    report = await world.sync()()

    booked = (await SqlTradeReader(world.engine).get(uuid.UUID(result.trade_id))).trade
    assert (report.closed, booked.status) == (1, TradeStatus.CLOSED)
    assert booked.realized_pnl is not None
    assert booked.realized_pnl > 0
    assert (await world.exchange().equity()).equity == Decimal(10000) + booked.realized_pnl


async def test_a_stop_hit_while_the_workflow_verifies_it_ends_closed_by_the_sync(
    time_skipping_env: WorkflowEnvironment, world: PaperWorld
) -> None:
    plain = world.exchange()
    exchange = StoppedAtOnce(
        market=plain.market,
        store=plain.store,
        limits=plain.limits,
        clock=plain.clock,
        read_pause_seconds=0,
        world=world,
    )

    result = await trade(time_skipping_env, world, exchange, LONG_SIGNAL)

    assert result.status == "unknown"
    world.now += timedelta(minutes=1)
    world.minutes(BTC, 6)
    report = await world.sync()()
    booked = (await SqlTradeReader(world.engine).get(uuid.UUID(result.trade_id))).trade
    assert (report.closed, booked.status) == (1, TradeStatus.CLOSED)
    assert booked.realized_pnl is not None
    assert booked.realized_pnl < 0


async def test_the_kill_switch_closes_the_pair_with_a_price_when_the_other_has_none(
    time_skipping_env: WorkflowEnvironment, world: PaperWorld
) -> None:
    await world.exchange().place_entry(LONG)
    await world.exchange().place_entry(SHORT)
    world.market.market_down = {ETH}
    activities = build_kill_switch_activities(
        exchange=world.exchange(), journal=SqlTradeJournal(world.engine)
    )
    async with Worker(
        time_skipping_env.client,
        task_queue=TASK_QUEUE,
        workflows=[KillSwitchWorkflow, NotifyWorkflow],
        activities=[*activities.all(), *Notifier().activities()],
    ):
        handle = await time_skipping_env.client.start_workflow(
            KillSwitchWorkflow.run,
            str(uuid.uuid4()),
            id=f"test.paper-kill.{uuid.uuid4()}",
            task_queue=TASK_QUEUE,
        )
        result = await finish(time_skipping_env, handle)

    assert (result.closed, result.clean) == ([BTC], False)
    assert await world.exchange().held_symbols() == {ETH}
