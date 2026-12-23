"""`KillSwitchWorkflow` with fake activities: the order of steps, and that a close is never blind.

Review focus 4: a worker that dies mid-kill-switch resumes; a close whose answer is lost is looked
up by `clOrdId` and not sent again. Carried item (a) is in `test_kill_switch_with_exchange.py`.
"""

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable

import pytest
import pytest_asyncio
from ops_fakes import CloseMode, FakeKill, Notifier, finish
from temporalio.client import WorkflowHandle
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from hub_common.temporal.retry import HTTP_CALL
from trading.adapters.temporal.ops_workflows import (
    KILL_CHECK_INTERVAL,
    KILL_CHECKS,
    KILL_MAX_SCAN_FAILURES,
    KillSwitchResult,
    KillSwitchWorkflow,
    NotifyWorkflow,
    kill_switch_workflow_id,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

TASK_QUEUE = "test-kill-switch"
HALT_ID = "01234567-89ab-cdef-0123-456789abcdef"
BTC = "BTCUSDT"
ETH = "ETHUSDT"
STICKY_CACHE = 1000
Run = Callable[[], Awaitable[KillSwitchResult]]


def worker(env: WorkflowEnvironment, kill: FakeKill, notifier: Notifier, *, sticky: bool) -> Worker:
    return Worker(
        env.client,
        task_queue=TASK_QUEUE,
        workflows=[KillSwitchWorkflow, NotifyWorkflow],
        activities=[*kill.activities(), *notifier.activities()],
        max_cached_workflows=STICKY_CACHE if sticky else 0,
    )


async def start(
    env: WorkflowEnvironment,
) -> WorkflowHandle[KillSwitchWorkflow, KillSwitchResult]:
    return await env.client.start_workflow(
        KillSwitchWorkflow.run,
        HALT_ID,
        id=f"test.kill.{uuid.uuid4()}",
        task_queue=TASK_QUEUE,
    )


@pytest.fixture
def kill() -> FakeKill:
    return FakeKill(positions={BTC, ETH})


@pytest.fixture
def notifier() -> Notifier:
    return Notifier()


@pytest_asyncio.fixture(loop_scope="session")
async def run(
    time_skipping_env: WorkflowEnvironment, kill: FakeKill, notifier: Notifier
) -> AsyncIterator[Run]:
    async def go() -> KillSwitchResult:
        return await finish(time_skipping_env, await start(time_skipping_env))

    async with worker(time_skipping_env, kill, notifier, sticky=True):
        yield go


async def test_kill_switch_cancels_orders_and_closes_every_position(
    run: Run, kill: FakeKill, notifier: Notifier
) -> None:
    result = await run()

    assert (result.cancelled, sorted(result.closed), result.clean) == (3, [BTC, ETH], True)
    assert kill.positions == set()
    assert sorted(kill.closes) == [(BTC, 1), (ETH, 1)]
    assert "critical" not in notifier.severities()
    assert len(notifier.sent) == 1  # one summary


async def test_kill_switch_with_nothing_open_ends_clean_without_closing(
    run: Run, kill: FakeKill
) -> None:
    kill.positions.clear()

    result = await run()

    assert (result.cancelled, result.closed, result.clean) == (3, [], True)
    assert kill.calls["kill_close"] == 0


async def test_kill_switch_cancels_before_it_looks_at_positions(run: Run, kill: FakeKill) -> None:
    await run()

    assert kill.order[:2] == ["kill_cancel_all", "kill_scan"]


async def test_kill_leaves_no_open_order_behind(run: Run, kill: FakeKill) -> None:
    # An entry that landed during the run brings its own stop-loss/take-profit orders; the last
    # step is a second `cancel_all`, after the last close.
    result = await run()

    assert kill.order[-1] == "kill_cancel_all"
    assert kill.calls["kill_cancel_all"] == 2
    assert result.clean is True


async def test_a_second_kill_run_for_the_same_halt_never_reuses_a_close_id(
    time_skipping_env: WorkflowEnvironment, kill: FakeKill, notifier: Notifier
) -> None:
    # `halt()` keeps the halt id while halted, so "call the API again" starts a new run with the
    # same halt id. Its close ids must differ from the first run's, or the exchange refuses them
    # (51016) or a lookup mistakes run 1's filled close for run 2's.
    async with worker(time_skipping_env, kill, notifier, sticky=True):
        await finish(time_skipping_env, await start(time_skipping_env))
        first = {(r, s, a) for (r, s, a) in kill.landed}
        kill.positions = {BTC, ETH}
        await finish(time_skipping_env, await start(time_skipping_env))

    second = kill.landed - first
    assert first
    assert second
    assert {r for r, _, _ in first}.isdisjoint({r for r, _, _ in second})
    assert all(len(r) == 8 for r, _, _ in first | second)


@pytest.mark.parametrize("mode", ["landed_lost", "timeout_landed"])
async def test_kill_switch_close_timeout_reconciles_not_resends(
    run: Run, kill: FakeKill, mode: CloseMode
) -> None:
    kill.positions = {BTC}
    kill.modes = {1: mode}

    result = await run()

    assert (result.closed, result.clean) == ([BTC], True)
    assert kill.closes == [(BTC, 1)]  # one send; the answer came from a lookup by clOrdId
    assert kill.calls["kill_reconcile_close"] >= 1


async def test_kill_switch_close_nobody_can_find_is_tried_again_under_a_new_id(
    run: Run, kill: FakeKill
) -> None:
    kill.positions = {BTC}
    kill.modes = {1: "unseen"}  # attempt 1 never reached the exchange

    result = await run()

    assert result.clean is True
    assert kill.closes == [(BTC, 1), (BTC, 2)]  # attempt 2 has its own clOrdId


@pytest.mark.parametrize("mode", ["refused", "read_failed"])
async def test_kill_close_that_provably_sent_nothing_is_not_reconciled(
    run: Run, kill: FakeKill, mode: CloseMode
) -> None:
    # Final review S3: a 2-minute lookup of an order that never existed delays every next symbol.
    kill.modes = {1: mode}

    result = await run()

    assert result.clean is True
    assert kill.calls["kill_reconcile_close"] == 0
    assert kill.closes == [(BTC, 1), (ETH, 1), (BTC, 2), (ETH, 2)]


async def test_kill_switch_reports_not_clean_after_three_checks(
    run: Run, kill: FakeKill, notifier: Notifier
) -> None:
    kill.positions = {BTC}
    kill.default_mode = "stuck"

    result = await run()

    assert result.clean is False
    assert kill.closes == [(BTC, n) for n in range(1, KILL_CHECKS + 1)]
    assert kill.calls["kill_scan"] == KILL_CHECKS + 1  # one look after the last close
    assert "critical" in notifier.severities()


async def test_a_scan_that_never_answers_ends_not_clean_with_a_critical_alert(
    run: Run, kill: FakeKill, notifier: Notifier
) -> None:
    kill.scan_failures = 10**6

    result = await run()  # the workflow must END, not fail, after the API answered 202

    assert result.clean is False
    assert notifier.severities() == ["critical"]  # one summary, critical
    assert kill.calls["kill_close"] == 0  # nothing known to close
    assert kill.order[-1] == "kill_cancel_all"


async def test_failed_scans_are_capped_at_exactly_three(run: Run, kill: FakeKill) -> None:
    kill.scan_failures = 10**6

    await run()

    assert kill.calls["kill_scan"] == KILL_MAX_SCAN_FAILURES * HTTP_CALL.maximum_attempts


async def test_kill_switch_recovers_when_the_exchange_comes_back_after_failed_scans(
    run: Run, kill: FakeKill, notifier: Notifier
) -> None:
    kill.scan_failures = HTTP_CALL.maximum_attempts * 2  # the first two scans give up

    result = await run()

    assert kill.positions == set()  # closed once the exchange answered
    assert sorted(result.closed) == [BTC, ETH]
    assert result.clean is True
    assert notifier.severities() == ["critical"]  # a scan failed during the run: still alerted


async def test_kill_switch_checks_are_five_seconds_apart_and_three_at_most() -> None:
    assert KILL_CHECKS == 3
    assert KILL_CHECK_INTERVAL.total_seconds() == 5


async def test_kill_switch_waits_for_an_entry_that_may_still_land(run: Run, kill: FakeKill) -> None:
    kill.positions.clear()
    kill.in_flight = {BTC}
    kill.settle_resolves = False

    result = await run()

    assert result.clean is False  # a `placing` trade is not "nothing left"
    assert kill.calls["kill_settle"] >= 1


async def test_kill_switch_still_closes_positions_when_cancel_all_fails(
    run: Run, kill: FakeKill, notifier: Notifier
) -> None:
    kill.cancel_fails = True

    result = await run()

    assert kill.positions == set()  # a failed cancel must not leave positions open
    assert (result.cancelled, result.clean) == (0, False)  # orders may remain: not clean
    assert "critical" in notifier.severities()


async def test_kill_switch_survives_a_worker_restart_mid_close(
    time_skipping_env: WorkflowEnvironment, kill: FakeKill, notifier: Notifier
) -> None:
    kill.hang_symbol = ETH
    async with worker(time_skipping_env, kill, notifier, sticky=False):
        handle = await start(time_skipping_env)
        await kill.hanging.wait()  # the first worker dies while closing ETH

    kill.hang_symbol = None
    async with worker(time_skipping_env, kill, notifier, sticky=True):
        result = await finish(time_skipping_env, handle)

    assert (sorted(result.closed), result.clean) == ([BTC, ETH], True)
    assert kill.positions == set()


async def test_workflow_id_names_the_halt() -> None:
    assert kill_switch_workflow_id(HALT_ID) == f"trading.kill-switch.{HALT_ID}"


async def test_kill_run_ends_while_core_is_down_so_a_new_round_can_start(
    time_skipping_env: WorkflowEnvironment, kill: FakeKill, notifier: Notifier
) -> None:
    # Code review C3: a run stuck on its summary counts as running, and the API only joins it.
    kill.positions = {BTC}
    kill.default_mode = "stuck"
    notifier.down = True
    async with worker(time_skipping_env, kill, notifier, sticky=True):
        handle = await start(time_skipping_env)
        result = await handle.result()
        description = await handle.describe()
        notifier.down = False
        await finish(time_skipping_env, handle)

    assert result.clean is False
    assert description.close_time is not None
    assert (description.close_time - description.start_time).total_seconds() < 60
    assert notifier.severities() == ["critical"]  # late, not lost
