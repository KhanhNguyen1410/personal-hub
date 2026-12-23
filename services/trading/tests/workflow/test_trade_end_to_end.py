"""`TradeWorkflow` with the real activities: use cases, `FakeExchange`, Postgres (spec §9, P4).

Only the approval (core) and notifications are fakes.
"""

import uuid
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from approval_probe import APPROVAL_ID, FakeCore
from fake_exchange import FakeExchange
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from temporalio import activity
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker
from testcontainers.core.container import DockerContainer
from trade_fakes import SIGNAL
from trading_db import reset_trading_tables

from hub_common.db import DatabaseSettings, create_database_engine
from hub_common.temporal.approval import SIGNAL as APPROVAL_SIGNAL
from hub_common.temporal.approval import NotificationRequest
from hub_tools.testing.service_db import migrated_service_database
from trading.adapters.db.risk_state import SqlRiskStateStore
from trading.adapters.db.trades import SqlTradeReader
from trading.adapters.temporal.workflows import TradeInput, TradeResult, TradeWorkflow
from trading.bootstrap import trade_activities
from trading.domain.errors import OrderOutcomeUnknown
from trading.domain.journal import TradeStatus
from trading.settings import TradingSettings

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="session")]

TASK_QUEUE = "test-trade-e2e"
MIGRATIONS_DIR = Path(__file__).parents[2] / "migrations"
EXPECTED_EVENTS = ["signal", "risk", "approval", "recheck", "order", "order", "stop_loss_verified"]


@pytest.fixture
def migrated_database(postgres: DockerContainer) -> DatabaseSettings:
    # Sync: alembic's env.py calls asyncio.run, which refuses to run inside the session loop.
    return migrated_service_database("trading", postgres, MIGRATIONS_DIR)


@pytest_asyncio.fixture(loop_scope="session")
async def engine(migrated_database: DatabaseSettings) -> AsyncIterator[AsyncEngine]:
    engine = create_database_engine(migrated_database)
    await reset_trading_tables(engine)
    yield engine
    await engine.dispose()


@pytest.fixture
def exchange() -> FakeExchange:
    fake = FakeExchange()
    fake.set_price(SIGNAL.symbol, Decimal(SIGNAL.entry))
    return fake


@pytest.fixture
def core() -> FakeCore:
    fake = FakeCore()
    fake.expire_status = "approved"
    return fake


def notifications(sent: list[NotificationRequest]) -> Callable[..., Any]:
    @activity.defn(name="send_notification")
    async def send_notification(request: NotificationRequest) -> None:
        sent.append(request)

    return send_notification


@pytest_asyncio.fixture(loop_scope="session")
async def worker(
    time_skipping_env: WorkflowEnvironment,
    engine: AsyncEngine,
    exchange: FakeExchange,
    core: FakeCore,
) -> AsyncIterator[list[NotificationRequest]]:
    acts = trade_activities(exchange=exchange, engine=engine, settings=TradingSettings())
    sent: list[NotificationRequest] = []
    async with Worker(
        time_skipping_env.client,
        task_queue=TASK_QUEUE,
        workflows=[TradeWorkflow],
        activities=[
            acts.prepare_trade,
            acts.recheck_and_size,
            acts.set_leverage,
            acts.place_entry,
            acts.reconcile_entry,
            acts.verify_stop_loss,
            acts.emergency_close,
            acts.reconcile_close,
            acts.mark_open,
            acts.mark_unknown,
            acts.mark_order_lost,
            acts.mark_failed,
            acts.mark_declined,
            acts.mark_cancelled,
            notifications(sent),
            *core.activities(),
        ],
    ):
        yield sent


async def run_trade(env: WorkflowEnvironment) -> TradeResult:
    return await env.client.execute_workflow(
        TradeWorkflow.run,
        TradeInput(signal=SIGNAL),
        id=f"test.trade-e2e.{uuid.uuid4()}",
        task_queue=TASK_QUEUE,
    )


@pytest.mark.usefixtures("worker")
async def test_signal_ends_open_with_a_stop_loss_on_the_exchange(
    time_skipping_env: WorkflowEnvironment, exchange: FakeExchange, engine: AsyncEngine
) -> None:
    result = await run_trade(time_skipping_env)

    assert result.status == "open"
    detail = await SqlTradeReader(engine).get(uuid.UUID(result.trade_id))
    position = (await exchange.positions())[0]
    assert detail.trade.status is TradeStatus.OPEN
    assert (position.size, position.stop_loss) == (detail.trade.qty, detail.trade.stop_loss)
    assert detail.trade.client_order_id == uuid.UUID(result.trade_id).hex
    assert [e.kind for e in detail.events] == EXPECTED_EVENTS
    assert exchange.leverage[SIGNAL.symbol] == detail.trade.leverage


@pytest.mark.usefixtures("worker")
async def test_lost_place_answer_still_leaves_exactly_one_order(
    time_skipping_env: WorkflowEnvironment, exchange: FakeExchange
) -> None:
    exchange.fail_next_place(with_=OrderOutcomeUnknown, after_accept=True)

    result = await run_trade(time_skipping_env)

    assert result.status == "open"
    assert len(exchange._orders) == 1
    assert len(await exchange.positions()) == 1


@pytest.mark.usefixtures("worker")
async def test_kill_switch_during_approval_never_places(
    time_skipping_env: WorkflowEnvironment,
    exchange: FakeExchange,
    engine: AsyncEngine,
    core: FakeCore,
) -> None:
    core.reads.append("approved")
    handle = await time_skipping_env.client.start_workflow(
        TradeWorkflow.run,
        TradeInput(signal=SIGNAL),
        id=f"test.trade-e2e.{uuid.uuid4()}",
        task_queue=TASK_QUEUE,
    )
    await core.is_created.wait()
    await SqlRiskStateStore(engine).halt(by="test", now=datetime.now(UTC))

    await handle.signal(APPROVAL_SIGNAL, APPROVAL_ID)

    result = await handle.result()
    assert (result.status, result.reason) == ("rejected_by_risk", "halted")
    assert exchange._orders == {}


@pytest.mark.usefixtures("worker")
async def test_order_lost_before_the_exchange_ends_unknown_with_an_alert(
    time_skipping_env: WorkflowEnvironment,
    exchange: FakeExchange,
    engine: AsyncEngine,
    worker: list[NotificationRequest],
) -> None:
    exchange.fail_next_place(with_=OrderOutcomeUnknown, after_accept=False)

    result = await run_trade(time_skipping_env)

    assert (result.status, result.reason) == ("unknown", "order_not_found")
    assert exchange._orders == {}
    detail = await SqlTradeReader(engine).get(uuid.UUID(result.trade_id))
    assert detail.trade.status is TradeStatus.UNKNOWN
    assert any(n.severity == "critical" for n in worker)


async def test_place_stuck_before_placing_is_cancelled_and_fenced_off(
    time_skipping_env: WorkflowEnvironment,
    exchange: FakeExchange,
    engine: AsyncEngine,
    worker: list[NotificationRequest],
) -> None:
    # A transaction holds the halt row FOR UPDATE (as a release does), so `place_entry` waits on
    # its FOR SHARE past the start-to-close timeout: `placing` is never committed.
    async with engine.connect() as locker:
        transaction = await locker.begin()
        await locker.execute(text("SELECT 1 FROM trading.halt_state WHERE id = 1 FOR UPDATE"))
        result = await run_trade(time_skipping_env)
        # The stalled activity then wakes up and meets `cancelled_stale → placing`: refused
        # before sending (unit: test_cancelled_unsent_trade_fences_off_a_late_place_call).
        await transaction.rollback()

    assert (result.status, result.reason) == ("cancelled_stale", "order_not_sent")
    assert exchange._orders == {}
    detail = await SqlTradeReader(engine).get(uuid.UUID(result.trade_id))
    assert detail.trade.status is TradeStatus.CANCELLED_STALE
    assert any(n.severity == "critical" for n in worker)
