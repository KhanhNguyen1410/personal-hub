"""`python -m learning.worker`: the Temporal worker of `learning` (task queue `learning`).

Outside the layers on purpose, like a `__main__`: it starts the process and asks `bootstrap` for
the activities, which an adapter module may not import.
"""

import asyncio

import structlog

from hub_common.auth import ServiceClientSettings
from hub_common.db import DatabaseSettings
from hub_common.log import configure_logging
from hub_common.observe import observe_process
from hub_common.otel import ObservabilitySettings
from hub_common.temporal import TemporalSettings, connect
from hub_common.temporal.worker import run_worker
from learning.adapters.temporal.schedule import ensure_morning_schedule
from learning.adapters.temporal.workflows import TASK_QUEUE, MorningPlanWorkflow
from learning.bootstrap import build_worker_dependencies
from learning.settings import LearningSettings

log = structlog.get_logger()


async def serve(settings: LearningSettings, observability: ObservabilitySettings) -> None:
    client = await connect(TemporalSettings(), metrics_port=observability.temporal_metrics_port)
    await ensure_morning_schedule(client)
    async with build_worker_dependencies(
        settings, DatabaseSettings(), ServiceClientSettings()
    ) as activities:
        log.info("learning_worker_started", task_queue=TASK_QUEUE)
        await run_worker(
            client, task_queue=TASK_QUEUE, workflows=[MorningPlanWorkflow], activities=activities
        )
    log.info("learning_worker_stopped")


async def main() -> None:
    configure_logging()  # before the settings: a bad one must be one JSON line too
    settings = LearningSettings()
    observability = ObservabilitySettings()
    stop_observing = observe_process(observability, log_level=settings.log_level)
    try:
        await serve(settings, observability)
    finally:
        stop_observing()


if __name__ == "__main__":
    asyncio.run(main())
