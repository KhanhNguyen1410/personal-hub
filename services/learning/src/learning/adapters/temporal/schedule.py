"""The Schedule that starts `MorningPlanWorkflow` every day at 07:00 Ho Chi Minh time."""

from datetime import timedelta
from typing import Final

from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleAlreadyRunningError,
    ScheduleOverlapPolicy,
    SchedulePolicy,
    ScheduleSpec,
    ScheduleUpdate,
    ScheduleUpdateInput,
)

from hub_common.temporal.time import BUSINESS_TZ
from learning.adapters.temporal.workflows import TASK_QUEUE, MorningPlanWorkflow

SCHEDULE_ID: Final = "learning.morning-plan"
CRON: Final = "0 7 * * *"
# WATCH: catchup < 24 h cùng overlap=SKIP là thứ giữ "mỗi ngày một lần": Temporal/worker chết lúc
# 07:00 thì chạy bù tới 08:00; đổi catchup lên ≥ 24 h là có thể chạy bù hai ngày liền nhau.
CATCHUP: Final = timedelta(hours=1)


def morning_schedule() -> Schedule:
    return Schedule(
        # Temporal appends the scheduled time to this id, one workflow id per run.
        action=ScheduleActionStartWorkflow(
            MorningPlanWorkflow.run, id=SCHEDULE_ID, task_queue=TASK_QUEUE
        ),
        spec=ScheduleSpec(cron_expressions=[CRON], time_zone_name=BUSINESS_TZ.key),
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP, catchup_window=CATCHUP),
    )


async def ensure_morning_schedule(client: Client) -> None:
    """Create the Schedule, or bring an existing one in line with this code."""
    schedule = morning_schedule()
    try:
        await client.create_schedule(SCHEDULE_ID, schedule)
    except ScheduleAlreadyRunningError:

        def replace(_: ScheduleUpdateInput) -> ScheduleUpdate:
            return ScheduleUpdate(schedule=schedule)

        await client.get_schedule_handle(SCHEDULE_ID).update(replace)
