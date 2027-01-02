"""When Temporal says a worker last took work, asked of a real Temporal server."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from idle_worker import Idle, nothing
from temporalio.client import Client
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from ops.adapters.temporal.pollers import TemporalPollers
from ops.application.errors import ProbeUnavailable
from ops.domain.health import STALE_AFTER, is_polling

pytestmark = pytest.mark.asyncio(loop_scope="session")
CLOSED_PORT = "127.0.0.1:1"


def queue() -> str:
    return f"pollers-{uuid.uuid4().hex[:8]}"


async def test_a_running_worker_is_seen_polling(local_temporal_env: WorkflowEnvironment) -> None:
    client, name = local_temporal_env.client, queue()

    async with Worker(client, task_queue=name, workflows=[Idle], activities=[nothing]):
        await client.execute_workflow(Idle.run, id=name, task_queue=name)
        last = await TemporalPollers(client).last_poll(name)

    assert last is not None
    assert last.tzinfo is not None
    assert is_polling(last, datetime.now(UTC))


async def test_a_worker_that_stopped_is_not_seen(local_temporal_env: WorkflowEnvironment) -> None:
    client, name = local_temporal_env.client, queue()
    async with Worker(client, task_queue=name, workflows=[Idle], activities=[nothing]):
        await client.execute_workflow(Idle.run, id=name, task_queue=name)

    last = await TemporalPollers(client).last_poll(name)

    # The server may still list the old poller for minutes (ADR-023): its age is what tells.
    two_minutes_later = datetime.now(UTC) + STALE_AFTER + timedelta(seconds=1)
    assert not is_polling(last, two_minutes_later)


async def test_a_queue_nobody_polls_has_no_last_poll(
    local_temporal_env: WorkflowEnvironment,
) -> None:
    assert await TemporalPollers(local_temporal_env.client).last_poll(queue()) is None


async def test_an_activity_only_gap_counts_as_not_polling(
    local_temporal_env: WorkflowEnvironment,
) -> None:
    client, name = local_temporal_env.client, queue()

    # Takes workflow tasks but never an activity: every workflow would hang.
    async with Worker(client, task_queue=name, workflows=[Idle]):
        await client.execute_workflow(Idle.run, id=name, task_queue=name)

        assert await TemporalPollers(client).last_poll(name) is None


async def test_an_unreachable_temporal_is_not_a_dead_worker() -> None:
    client = await Client.connect(CLOSED_PORT, lazy=True)

    with pytest.raises(ProbeUnavailable):
        await TemporalPollers(client).last_poll("learning")
