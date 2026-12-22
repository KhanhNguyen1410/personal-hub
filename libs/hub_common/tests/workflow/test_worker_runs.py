"""`run_worker` serves a task queue until the process is told to stop."""

import asyncio
import os
import signal
import uuid

import pytest
from temporal_greeting import GreetingWorkflow, compose_greeting
from temporalio.testing import WorkflowEnvironment

from hub_common.temporal.worker import run_worker

pytestmark = pytest.mark.asyncio(loop_scope="session")

TASK_QUEUE = "test-worker"
STOP_TIMEOUT_SECONDS = 15


async def test_worker_executes_a_trivial_workflow_and_stops_on_sigterm(
    time_skipping_env: WorkflowEnvironment,
) -> None:
    client = time_skipping_env.client
    worker = asyncio.create_task(
        run_worker(
            client,
            task_queue=TASK_QUEUE,
            workflows=[GreetingWorkflow],
            activities=[compose_greeting],
        )
    )

    result = await client.execute_workflow(
        GreetingWorkflow.run, "hub", id=f"test.greeting.{uuid.uuid4()}", task_queue=TASK_QUEUE
    )
    # WATCH: workflow đã xong nghĩa là worker đã chạy, nên handler SIGTERM đã gắn; gửi trước lúc
    # đó thì SIGTERM giết luôn pytest.
    os.kill(os.getpid(), signal.SIGTERM)
    await asyncio.wait_for(worker, STOP_TIMEOUT_SECONDS)

    assert result == "hello hub"
