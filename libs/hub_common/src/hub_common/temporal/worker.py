"""Run a Temporal worker until the container is told to stop."""

import asyncio
import signal
from collections.abc import Callable, Sequence
from datetime import timedelta
from typing import Any, Final

from temporalio.client import Client
from temporalio.worker import Worker

from hub_common.temporal.interceptors import ActivityContextInterceptor

# LEARN: `docker stop` gửi SIGTERM, Ctrl+C gửi SIGINT; cả hai đều là "dừng êm".
STOP_SIGNALS: Final = (signal.SIGTERM, signal.SIGINT)
# WATCH: phải nhỏ hơn stop_grace_period của Compose (mặc định 10 s) thì mới kịp xong trước SIGKILL.
GRACEFUL_SHUTDOWN: Final = timedelta(seconds=10)


async def run_worker(
    client: Client,
    *,
    task_queue: str,
    workflows: Sequence[type],
    activities: Sequence[Callable[..., Any]],
) -> None:
    """Poll `task_queue` until SIGTERM or SIGINT, then let running activities finish.

    Activities must be `async def`: the worker gets no thread pool for blocking ones.
    """
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for stop_signal in STOP_SIGNALS:
        loop.add_signal_handler(stop_signal, stop.set)
    try:
        worker = Worker(
            client,
            task_queue=task_queue,
            workflows=workflows,
            activities=activities,
            graceful_shutdown_timeout=GRACEFUL_SHUTDOWN,
            interceptors=[ActivityContextInterceptor()],
        )
        # JAVA≈: giống WorkerFactory.start() rồi shutdown() trong @PreDestroy; `async with` gọi
        # worker.shutdown() khi thoát khối, kể cả khi có lỗi.
        async with worker:
            await stop.wait()
    finally:
        for stop_signal in STOP_SIGNALS:
            loop.remove_signal_handler(stop_signal)
