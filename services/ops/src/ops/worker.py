"""`python -m ops.worker`: the Temporal worker of `ops` (task queue `ops`).

Outside the layers on purpose, like a `__main__`: it starts the process and asks `bootstrap` for
the activities, which an adapter module may not import.
"""

import asyncio
import logging

import structlog

from hub_common.auth import ServiceClientSettings
from hub_common.db import DatabaseSettings
from hub_common.log import configure_logging
from hub_common.observe import observe_process
from hub_common.otel import ObservabilitySettings
from hub_common.temporal import TemporalSettings, connect
from hub_common.temporal.worker import run_worker
from ops.adapters.temporal.schedule import ensure_health_schedule
from ops.adapters.temporal.workflows import TASK_QUEUE, HealthCheckWorkflow, RecoverWorkflow
from ops.bootstrap import build_worker_dependencies
from ops.settings import OpsSettings

log = structlog.get_logger()

WORKFLOWS = [HealthCheckWorkflow, RecoverWorkflow]


async def serve(settings: OpsSettings, observability: ObservabilitySettings) -> None:
    client = await connect(TemporalSettings(), metrics_port=observability.temporal_metrics_port)
    await ensure_health_schedule(client, settings)
    async with build_worker_dependencies(
        client, settings, DatabaseSettings(), ServiceClientSettings()
    ) as activities:
        log.info("ops_worker_started", task_queue=TASK_QUEUE)
        await run_worker(client, task_queue=TASK_QUEUE, workflows=WORKFLOWS, activities=activities)
    log.info("ops_worker_stopped")


async def main() -> None:
    configure_logging()  # before the settings: a bad one must be one JSON line too
    settings = OpsSettings()
    observability = ObservabilitySettings()
    stop_observing = observe_process(observability, log_level=settings.log_level)
    # Every check asks three services: one INFO line each would drown the rest of the log.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        await serve(settings, observability)
    finally:
        stop_observing()


if __name__ == "__main__":
    asyncio.run(main())
