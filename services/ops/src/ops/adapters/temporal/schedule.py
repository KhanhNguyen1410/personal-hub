"""The Schedule that starts `HealthCheckWorkflow` every minute."""

from datetime import timedelta
from typing import Final

from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleAlreadyRunningError,
    ScheduleIntervalSpec,
    ScheduleOverlapPolicy,
    SchedulePolicy,
    ScheduleSpec,
    ScheduleUpdate,
    ScheduleUpdateInput,
)

from ops.adapters.temporal.workflows import TASK_QUEUE, HealthCheckInput, HealthCheckWorkflow
from ops.settings import OpsSettings

SCHEDULE_ID: Final = "ops.health-check"
CHECK_EVERY: Final = timedelta(seconds=60)
# A check that was missed is worthless: the next one sees the same thing.
CATCHUP: Final = timedelta(minutes=1)


def health_schedule(settings: OpsSettings) -> Schedule:
    return Schedule(
        action=ScheduleActionStartWorkflow(
            HealthCheckWorkflow.run,
            HealthCheckInput(
                approval_ttl_seconds=settings.approval_ttl_seconds,
                ask_again_seconds=settings.ask_again_seconds,
            ),
            id=SCHEDULE_ID,
            task_queue=TASK_QUEUE,
        ),
        spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=CHECK_EVERY)]),
        # WATCH: SKIP không chỉ để đỡ việc: hai lượt kiểm chạy cùng lúc sẽ đếm sai `misses`.
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP, catchup_window=CATCHUP),
    )


async def ensure_health_schedule(client: Client, settings: OpsSettings) -> None:
    """Create the Schedule, or bring an existing one in line with this code."""
    schedule = health_schedule(settings)
    try:
        await client.create_schedule(SCHEDULE_ID, schedule)
    except ScheduleAlreadyRunningError:

        def replace(_: ScheduleUpdateInput) -> ScheduleUpdate:
            return ScheduleUpdate(schedule=schedule)

        await client.get_schedule_handle(SCHEDULE_ID).update(replace)
