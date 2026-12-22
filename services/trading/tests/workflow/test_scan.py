"""`ScanWorkflow`: one `TradeWorkflow` per signal, never two for one candle (plan-p4 Task 8)."""

import contextlib
import itertools
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from approval_probe import FakeCore
from ops_fakes import FakeScan
from temporalio.service import RPCError
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker
from trade_fakes import ACCEPTED, SIGNAL, FakeTrading

from hub_common.temporal.client import DATA_CONVERTER
from trading.adapters.temporal.activities import Prepared, SignalDTO
from trading.adapters.temporal.ops_workflows import ScanInput, ScanResult, ScanWorkflow
from trading.adapters.temporal.workflows import TradeWorkflow, trade_workflow_id

pytestmark = pytest.mark.asyncio(loop_scope="session")

TASK_QUEUE = "test-scan"
BASE = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)
CANDLES = itertools.count()


class Scan:
    """What a test needs to run a scan and look at the children it started."""

    def __init__(  # noqa: PLR0913, PLR0917 - a bag of what the tests look at
        self,
        env: WorkflowEnvironment,
        fake: FakeScan,
        trading: FakeTrading,
        btc: SignalDTO,
        eth: SignalDTO,
    ) -> None:
        self.env, self.fake, self.trading = env, fake, trading
        self.btc, self.eth = btc, eth
        self.children: list[str] = []
        self.runs = 0

    async def run(self, *, ttl: int | None = None) -> ScanResult:
        self.runs += 1
        arg = ScanInput() if ttl is None else ScanInput(approval_ttl_seconds=ttl)
        result = await self.env.client.execute_workflow(
            ScanWorkflow.run, arg, id=f"test.scan.{id(self)}.{self.runs}", task_queue=TASK_QUEUE
        )
        self.children.extend(result.started)
        return result

    async def terminate_children(self) -> None:
        # WATCH: a trade left waiting for approval keeps a timer in the shared time-skipping
        # server; with no worker left for it, the next test file that skips time hangs.
        for workflow_id in self.children:
            with contextlib.suppress(RPCError):
                await self.env.client.get_workflow_handle(workflow_id).terminate()

    async def finish_children(self, signals: list[SignalDTO]) -> None:
        for signal in signals:
            handle = self.env.client.get_workflow_handle(trade_workflow_id(signal))
            await handle.result()


@pytest.fixture
def candle() -> datetime:
    """A candle no other test used: workflow ids are per signal and the server is shared."""
    return BASE + timedelta(minutes=30 * next(CANDLES))


@pytest.fixture
def btc(candle: datetime) -> SignalDTO:
    return replace(SIGNAL, candle_open_at=candle)


@pytest.fixture
def eth(btc: SignalDTO) -> SignalDTO:
    return replace(btc, symbol="ETH-USDT-SWAP")


@pytest.fixture
def trading() -> FakeTrading:
    # A signal the risk gate refuses ends its trade workflow at once; the scan is what we test.
    refused = Prepared(
        trade_id=None, plan=None, rejected="position_open", status="rejected_by_risk"
    )
    return FakeTrading(prepared=refused)


@pytest.fixture
def core() -> FakeCore:
    core = FakeCore()
    core.expire_status = "approved"
    return core


# WATCH: env riêng cho file này. Trade chờ duyệt còn timer trong server; nếu dùng chung env
# session thì file test sau (đợi nhảy thời gian) bị treo vì timer của workflow không còn worker.
@pytest_asyncio.fixture(scope="module", loop_scope="session")
async def scan_env() -> AsyncIterator[WorkflowEnvironment]:
    env = await WorkflowEnvironment.start_time_skipping(data_converter=DATA_CONVERTER)
    try:
        yield env
    finally:
        await env.shutdown()


@pytest_asyncio.fixture(loop_scope="session")
async def scan(  # noqa: PLR0913, PLR0917 - fixtures
    scan_env: WorkflowEnvironment,
    trading: FakeTrading,
    core: FakeCore,
    btc: SignalDTO,
    eth: SignalDTO,
) -> AsyncIterator[Scan]:
    fake = FakeScan(signals=[btc, eth])
    async with Worker(
        scan_env.client,
        task_queue=TASK_QUEUE,
        workflows=[ScanWorkflow, TradeWorkflow],
        activities=[*fake.activities(), *trading.activities(), *core.activities()],
    ):
        scan = Scan(scan_env, fake, trading, btc, eth)
        yield scan
        await scan.terminate_children()


async def test_scan_starts_one_trade_workflow_per_signal(scan: Scan) -> None:
    result = await scan.run()
    await scan.finish_children([scan.btc, scan.eth])

    assert result.signals == 2
    assert sorted(result.started) == sorted(trade_workflow_id(s) for s in (scan.btc, scan.eth))
    assert scan.trading.calls["prepare_trade"] == 2


async def test_scan_without_signals_starts_nothing(scan: Scan) -> None:
    scan.fake.signals = []

    result = await scan.run()

    assert (result.signals, result.started) == (0, [])
    assert scan.trading.calls["prepare_trade"] == 0


async def test_scan_twice_for_same_candle_starts_no_duplicate(scan: Scan) -> None:
    scan.fake.signals = [scan.btc]
    first = await scan.run()
    await scan.finish_children([scan.btc])  # the first trade workflow is already CLOSED

    second = await scan.run()

    assert (len(first.started), second.started) == (1, [])
    assert second.signals == 1  # it still saw the signal; it just did not start it again
    assert scan.trading.calls["prepare_trade"] == 1


async def test_scan_while_the_trade_workflow_for_that_candle_is_running_starts_no_duplicate(
    scan: Scan, core: FakeCore
) -> None:
    scan.trading.prepared = ACCEPTED  # it asks for approval and waits
    scan.fake.signals = [scan.btc]
    first = await scan.run()
    await core.is_created.wait()

    second = await scan.run()

    assert (len(first.started), second.started) == (1, [])


async def test_a_new_candle_starts_a_new_trade_workflow(scan: Scan) -> None:
    scan.fake.signals = [scan.btc]
    await scan.run()
    await scan.finish_children([scan.btc])

    following = replace(scan.btc, candle_open_at=scan.btc.candle_open_at + timedelta(minutes=15))
    scan.fake.signals = [following]
    second = await scan.run()
    await scan.finish_children([following])

    assert second.started == [trade_workflow_id(following)]


async def test_scan_hands_the_approval_ttl_to_every_trade(scan: Scan, core: FakeCore) -> None:
    scan.trading.prepared = ACCEPTED
    scan.fake.signals = [scan.btc]

    await scan.run(ttl=123)
    await core.is_created.wait()  # the child asked core for the approval

    assert [r.ttl_seconds for r in core.created] == [123]


async def test_trade_workflows_outlive_the_scan_that_started_them(
    scan: Scan, core: FakeCore
) -> None:
    scan.trading.prepared = ACCEPTED  # waits for approval long after the scan ended
    scan.fake.signals = [scan.btc]

    await scan.run()
    await core.is_created.wait()

    handle = scan.env.client.get_workflow_handle(trade_workflow_id(scan.btc))
    description = await handle.describe()
    assert description.status is not None
    assert description.status.name == "RUNNING"
