"""The two Schedules: `trading.scan` every closed 15-minute candle, `trading.sync` every minute."""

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

from trading.adapters.temporal.ops_workflows import ScanInput, ScanWorkflow, SyncWorkflow
from trading.adapters.temporal.workflows import TASK_QUEUE
from trading.settings import TradingSettings

SCAN_SCHEDULE_ID: Final = "trading.scan"
SYNC_SCHEDULE_ID: Final = "trading.sync"
SCAN_EVERY: Final = timedelta(minutes=15)
# The candle closes on the quarter hour; the exchange needs a moment to publish it.
SCAN_OFFSET: Final = timedelta(seconds=10)
# WATCH: tín hiệu cũ hơn một nến vô nghĩa: chạy bù tối đa 5 phút, rồi bỏ.
SCAN_CATCHUP: Final = timedelta(minutes=5)
SYNC_EVERY: Final = timedelta(seconds=60)
SYNC_CATCHUP: Final = timedelta(minutes=1)


def scan_schedule(settings: TradingSettings) -> Schedule:
    return Schedule(
        action=ScheduleActionStartWorkflow(
            ScanWorkflow.run,
            ScanInput(approval_ttl_seconds=settings.approval_ttl_seconds),
            id=SCAN_SCHEDULE_ID,
            task_queue=TASK_QUEUE,
        ),
        spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=SCAN_EVERY, offset=SCAN_OFFSET)]),
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP, catchup_window=SCAN_CATCHUP),
    )


def sync_schedule() -> Schedule:
    return Schedule(
        action=ScheduleActionStartWorkflow(
            SyncWorkflow.run, id=SYNC_SCHEDULE_ID, task_queue=TASK_QUEUE
        ),
        spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=SYNC_EVERY)]),
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP, catchup_window=SYNC_CATCHUP),
    )


async def ensure_trading_schedules(client: Client, settings: TradingSettings) -> None:
    """Create both Schedules, or bring existing ones in line with this code."""
    await _ensure(client, SCAN_SCHEDULE_ID, scan_schedule(settings))
    await _ensure(client, SYNC_SCHEDULE_ID, sync_schedule())


async def _ensure(client: Client, schedule_id: str, schedule: Schedule) -> None:
    try:
        await client.create_schedule(schedule_id, schedule)
    except ScheduleAlreadyRunningError:

        def replace(_: ScheduleUpdateInput) -> ScheduleUpdate:
            return ScheduleUpdate(schedule=schedule)

        await client.get_schedule_handle(schedule_id).update(replace)
