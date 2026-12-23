"""The two Schedules: scan every 15 minutes (offset 10 s), sync every minute, never overlapping."""

from datetime import timedelta

import pytest
from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleOverlapPolicy,
)
from temporalio.testing import WorkflowEnvironment

from trading.adapters.temporal.ops_workflows import ScanInput
from trading.adapters.temporal.schedules import (
    SCAN_SCHEDULE_ID,
    SYNC_SCHEDULE_ID,
    ensure_trading_schedules,
)
from trading.adapters.temporal.workflows import TASK_QUEUE
from trading.settings import TradingSettings

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def described(client: Client, schedule_id: str) -> Schedule:
    return (await client.get_schedule_handle(schedule_id).describe()).schedule


async def test_schedules_are_15m_offset_10s_and_60s_skip_overlap(
    local_temporal_env: WorkflowEnvironment,
) -> None:
    client = local_temporal_env.client

    await ensure_trading_schedules(client, TradingSettings())
    await ensure_trading_schedules(client, TradingSettings())  # the worker calls it at every start

    scan = await described(client, SCAN_SCHEDULE_ID)
    sync = await described(client, SYNC_SCHEDULE_ID)
    assert (scan.spec.intervals[0].every, scan.spec.intervals[0].offset) == (
        timedelta(minutes=15),
        timedelta(seconds=10),
    )
    assert sync.spec.intervals[0].every == timedelta(seconds=60)
    assert scan.policy.overlap == sync.policy.overlap == ScheduleOverlapPolicy.SKIP
    assert scan.policy.catchup_window == timedelta(minutes=5)  # an old signal is worthless
    assert sync.policy.catchup_window == timedelta(minutes=1)


async def test_schedule_ids_and_actions_match_the_plan(
    local_temporal_env: WorkflowEnvironment,
) -> None:
    client = local_temporal_env.client
    await ensure_trading_schedules(client, TradingSettings())

    assert (SCAN_SCHEDULE_ID, SYNC_SCHEDULE_ID) == ("trading.scan", "trading.sync")
    scan = await described(client, SCAN_SCHEDULE_ID)
    sync = await described(client, SYNC_SCHEDULE_ID)
    assert isinstance(scan.action, ScheduleActionStartWorkflow)
    assert isinstance(sync.action, ScheduleActionStartWorkflow)
    assert (scan.action.workflow, scan.action.task_queue) == ("ScanWorkflow", TASK_QUEUE)
    assert (sync.action.workflow, sync.action.task_queue) == ("SyncWorkflow", TASK_QUEUE)
    assert scan.state.paused is False
    assert sync.state.paused is False


async def test_scan_schedule_carries_the_approval_ttl_from_settings(
    local_temporal_env: WorkflowEnvironment,
) -> None:
    client = local_temporal_env.client
    settings = TradingSettings(approval_ttl_seconds=300)

    await ensure_trading_schedules(client, settings)

    scan = await described(client, SCAN_SCHEDULE_ID)
    assert isinstance(scan.action, ScheduleActionStartWorkflow)
    args = await client.data_converter.decode(scan.action.args, [ScanInput])
    assert args == [ScanInput(approval_ttl_seconds=300)]
