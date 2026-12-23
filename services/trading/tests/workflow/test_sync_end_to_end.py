"""`SyncWorkflow` with the real activity on Postgres and `FakeExchange`."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import pytest_asyncio
from builders import stored_signal
from fake_exchange import FakeExchange
from fake_starter import FakeKillSwitchStarter
from ops_fakes import Notifier, finish
from sqlalchemy.ext.asyncio import AsyncEngine
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker
from testcontainers.core.container import DockerContainer
from trading_db import reset_trading_tables

from hub_common.db import DatabaseSettings, create_database_engine
from hub_tools.testing.service_db import migrated_service_database
from trading.adapters.db.snapshots import SqlSnapshotStore
from trading.adapters.db.trades import SqlTradeJournal, SqlTradeReader
from trading.adapters.temporal.ops_workflows import NotifyWorkflow, SyncResult, SyncWorkflow
from trading.bootstrap import sync_activities
from trading.domain.journal import TradeFields, TradeStatus
from trading.domain.market import EntryOrder, Side
from trading.settings import TradingSettings

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="session")]

TASK_QUEUE = "test-sync-e2e"
MIGRATIONS_DIR = Path(__file__).parents[2] / "migrations"
SYMBOL = "BTCUSDT"
NOW = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)
OPENED = NOW - timedelta(hours=1)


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
def exchange() -> FakeExchange:
    fake = FakeExchange(clock=lambda: NOW)
    fake.set_price(SYMBOL, Decimal(100000))
    return fake


@pytest_asyncio.fixture(loop_scope="session")
async def notifier(
    time_skipping_env: WorkflowEnvironment, engine: AsyncEngine, exchange: FakeExchange
) -> AsyncIterator[Notifier]:
    notifier = Notifier()
    activities = sync_activities(
        exchange=exchange,
        engine=engine,
        starter=FakeKillSwitchStarter(),
        settings=TradingSettings(),
        clock=lambda: NOW,
    )
    async with Worker(
        time_skipping_env.client,
        task_queue=TASK_QUEUE,
        workflows=[SyncWorkflow, NotifyWorkflow],
        activities=[activities.sync_account, *notifier.activities()],
    ):
        yield notifier


async def open_trade(journal: SqlTradeJournal, exchange: FakeExchange) -> uuid.UUID:
    """A trade the way TradeWorkflow leaves it: `open`, with its position on the exchange."""
    trade_id = await journal.open_signal(stored_signal(symbol=SYMBOL), now=OPENED)
    assert isinstance(trade_id, uuid.UUID)
    fields = TradeFields(client_order_id=trade_id.hex)
    await journal.transition(
        trade_id, TradeStatus.PLACING, event="order", detail={}, now=OPENED, fields=fields
    )
    await journal.transition(
        trade_id, TradeStatus.OPEN, event="stop_loss_verified", detail={}, now=OPENED
    )
    await exchange.place_entry(
        EntryOrder(
            symbol=SYMBOL,
            side=Side.BUY,
            qty=Decimal("0.05"),
            stop_loss=Decimal(99000),
            take_profit=Decimal(102000),
            client_order_id=trade_id.hex,
        )
    )
    return trade_id


async def run_sync(env: WorkflowEnvironment, *, notes: bool = False) -> SyncResult:
    handle = await env.client.start_workflow(
        SyncWorkflow.run, id=f"test.sync-e2e.{uuid.uuid4()}", task_queue=TASK_QUEUE
    )
    return await (finish(env, handle) if notes else handle.result())


@pytest.mark.usefixtures("notifier")
async def test_sync_closes_the_journal_trade_when_the_stop_loss_filled_on_the_exchange(
    time_skipping_env: WorkflowEnvironment, engine: AsyncEngine, exchange: FakeExchange
) -> None:
    trade_id = await open_trade(SqlTradeJournal(engine), exchange)
    exchange.hit_stop(SYMBOL)  # -50 USDT

    result = await run_sync(time_skipping_env, notes=True)

    detail = await SqlTradeReader(engine).get(trade_id)
    assert result.closed == 1
    assert detail.trade.status is TradeStatus.CLOSED
    assert (detail.trade.realized_pnl, detail.trade.closed_at) == (Decimal(-50), NOW)
    assert (await SqlSnapshotStore(engine).latest()) is not None


async def test_sync_notifies_the_close_and_keeps_snapshotting(
    time_skipping_env: WorkflowEnvironment,
    engine: AsyncEngine,
    exchange: FakeExchange,
    notifier: Notifier,
) -> None:
    await open_trade(SqlTradeJournal(engine), exchange)
    exchange.hit_stop(SYMBOL)

    await run_sync(time_skipping_env, notes=True)
    again = await run_sync(time_skipping_env)

    assert again.closed == 0  # the second run finds nothing left to close
    assert [n.severity for n in notifier.sent] == ["info"]
    assert "-50" in notifier.sent[0].title


@pytest.mark.usefixtures("notifier")
async def test_sync_leaves_a_trade_open_while_its_position_stands(
    time_skipping_env: WorkflowEnvironment, engine: AsyncEngine, exchange: FakeExchange
) -> None:
    trade_id = await open_trade(SqlTradeJournal(engine), exchange)

    result = await run_sync(time_skipping_env)

    detail = await SqlTradeReader(engine).get(trade_id)
    snapshot = await SqlSnapshotStore(engine).latest()
    assert (result.closed, detail.trade.status) == (0, TradeStatus.OPEN)
    assert snapshot is not None
    assert [p.symbol for p in snapshot.positions] == [SYMBOL]
