"""The morning Schedule: 07:00 Ho Chi Minh, never two runs at once, catch up for one hour only."""

from datetime import timedelta

import pytest
from temporalio.client import ScheduleOverlapPolicy, ScheduleRange
from temporalio.testing import WorkflowEnvironment

from learning.adapters.temporal.schedule import SCHEDULE_ID, ensure_morning_schedule

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_schedule_spec_is_7am_ho_chi_minh_skip_overlap(
    local_temporal_env: WorkflowEnvironment,
) -> None:
    client = local_temporal_env.client

    await ensure_morning_schedule(client)
    await ensure_morning_schedule(client)  # the worker calls it at every start

    described = await client.get_schedule_handle(SCHEDULE_ID).describe()
    spec, policy = described.schedule.spec, described.schedule.policy
    # The server stores the cron as a calendar: minute 0, hour 7, every day.
    calendar = spec.calendars[0]
    assert (calendar.hour, calendar.minute) == ((ScheduleRange(7),), (ScheduleRange(0),))
    assert spec.time_zone_name == "Asia/Ho_Chi_Minh"
    assert (policy.overlap, policy.catchup_window) == (
        ScheduleOverlapPolicy.SKIP,
        timedelta(hours=1),
    )
