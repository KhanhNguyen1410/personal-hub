"""The Schedule `ops.health-check`, on a real Temporal server."""

from datetime import timedelta

import pytest
from temporalio.client import ScheduleActionStartWorkflow, ScheduleOverlapPolicy
from temporalio.testing import WorkflowEnvironment

from ops.adapters.temporal.schedule import SCHEDULE_ID, ensure_health_schedule
from ops.adapters.temporal.workflows import TASK_QUEUE, HealthCheckInput
from ops.settings import OpsSettings

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_the_check_runs_every_minute_and_never_overlaps(
    local_temporal_env: WorkflowEnvironment,
) -> None:
    client = local_temporal_env.client

    await ensure_health_schedule(client, OpsSettings())
    await ensure_health_schedule(client, OpsSettings())  # the worker calls it at every start

    schedule = (await client.get_schedule_handle("ops.health-check").describe()).schedule
    assert SCHEDULE_ID == "ops.health-check"
    assert [i.every for i in schedule.spec.intervals] == [timedelta(seconds=60)]
    assert schedule.policy.overlap == ScheduleOverlapPolicy.SKIP
    assert schedule.policy.catchup_window == timedelta(minutes=1)
    assert schedule.state.paused is False


async def test_a_changed_setting_reaches_an_existing_schedule(
    local_temporal_env: WorkflowEnvironment,
) -> None:
    client = local_temporal_env.client
    await ensure_health_schedule(client, OpsSettings())

    await ensure_health_schedule(client, OpsSettings(approval_ttl_seconds=60, ask_again_seconds=90))

    action = (await client.get_schedule_handle(SCHEDULE_ID).describe()).schedule.action
    assert isinstance(action, ScheduleActionStartWorkflow)
    assert (action.workflow, action.task_queue) == ("HealthCheckWorkflow", TASK_QUEUE)
    args = await client.data_converter.decode(action.args, [HealthCheckInput])
    assert args == [HealthCheckInput(approval_ttl_seconds=60, ask_again_seconds=90)]
