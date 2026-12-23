"""`prepare_worker`: the account check comes first, the Schedules after it (carried item f)."""

import contextlib

import pytest
from temporalio.service import RPCError
from temporalio.testing import WorkflowEnvironment

from trading.adapters.temporal.schedules import SCAN_SCHEDULE_ID, SYNC_SCHEDULE_ID
from trading.domain.errors import PositionModeUnsupported
from trading.settings import TradingSettings
from trading.worker import prepare_worker

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_worker_ensures_schedules_at_start_after_the_preflight(
    local_temporal_env: WorkflowEnvironment,
) -> None:
    events: list[str] = []

    async def preflight() -> None:
        events.append("preflight")

    await prepare_worker(local_temporal_env.client, TradingSettings(), preflight)

    for schedule_id in (SCAN_SCHEDULE_ID, SYNC_SCHEDULE_ID):
        await local_temporal_env.client.get_schedule_handle(schedule_id).describe()
    assert events == ["preflight"]


async def test_worker_creates_no_schedule_when_the_account_is_not_in_net_mode(
    local_temporal_env: WorkflowEnvironment,
) -> None:
    client = local_temporal_env.client
    for schedule_id in (SCAN_SCHEDULE_ID, SYNC_SCHEDULE_ID):
        with contextlib.suppress(RPCError):  # absent when this test runs alone
            await client.get_schedule_handle(schedule_id).delete()

    async def preflight() -> None:
        message = "hedge mode"
        raise PositionModeUnsupported(message)

    with pytest.raises(PositionModeUnsupported):
        await prepare_worker(client, TradingSettings(), preflight)

    with pytest.raises(Exception, match=r"not found|NOT_FOUND"):
        await client.get_schedule_handle(SCAN_SCHEDULE_ID).describe()
