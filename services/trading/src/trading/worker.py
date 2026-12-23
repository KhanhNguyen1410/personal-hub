"""`python -m trading.worker`: the Temporal worker of `trading` (task queue `trading`).

The only process that holds the Bybit key (read from `/run/secrets` files). Outside the layers on
purpose, like a `__main__`: it starts the process and asks `bootstrap` for the activities.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

import structlog
from temporalio.client import Client

from hub_common.auth import ServiceClientSettings
from hub_common.db import DatabaseSettings
from hub_common.log import configure_logging
from hub_common.observe import observe_process
from hub_common.otel import ObservabilitySettings
from hub_common.temporal import TemporalSettings, connect
from hub_common.temporal.worker import run_worker
from trading.adapters.temporal.ops_workflows import (
    KillSwitchWorkflow,
    NotifyWorkflow,
    ScanWorkflow,
    SyncWorkflow,
)
from trading.adapters.temporal.schedules import ensure_trading_schedules
from trading.adapters.temporal.workflows import TASK_QUEUE, TradeWorkflow
from trading.bootstrap import build_worker_dependencies
from trading.secrets import BybitCredentials
from trading.settings import TradingSettings

log = structlog.get_logger()

WORKFLOWS = [TradeWorkflow, ScanWorkflow, SyncWorkflow, KillSwitchWorkflow, NotifyWorkflow]
# httpx logs every request at INFO (method, URL with its query); the worker calls Bybit and core
# several times a minute. Failures still reach the log through our own exceptions.
HTTP_LOG_LEVEL = logging.WARNING


def quiet_http_logs() -> None:
    logging.getLogger("httpx").setLevel(HTTP_LOG_LEVEL)


async def prepare_worker(
    client: Client, settings: TradingSettings, preflight: Callable[[], Awaitable[None]]
) -> None:
    """Check the account first, then register the Schedules.

    WATCH: thứ tự này là chủ ý: tài khoản chưa ở chế độ one-way thì không có Schedule nào được
    tạo, nên không có lệnh nào tự chạy trên một tài khoản sai cấu hình.
    """
    await preflight()
    await ensure_trading_schedules(client, settings)


async def serve(settings: TradingSettings, observability: ObservabilitySettings) -> None:
    client = await connect(TemporalSettings(), metrics_port=observability.temporal_metrics_port)
    async with build_worker_dependencies(
        settings, DatabaseSettings(), ServiceClientSettings(), BybitCredentials()
    ) as deps:
        await prepare_worker(client, settings, deps.preflight)
        log.info("trading_worker_started", task_queue=TASK_QUEUE)
        await run_worker(
            client, task_queue=TASK_QUEUE, workflows=WORKFLOWS, activities=deps.activities
        )
    log.info("trading_worker_stopped")


async def main() -> None:
    configure_logging()  # before the settings: a bad one must be one JSON line too
    settings = TradingSettings()
    observability = ObservabilitySettings()
    stop_observing = observe_process(observability, log_level=settings.log_level)
    quiet_http_logs()
    try:
        await serve(settings, observability)
    finally:
        stop_observing()


if __name__ == "__main__":
    asyncio.run(main())
