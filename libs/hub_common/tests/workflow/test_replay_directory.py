"""`replay_directory` replays every saved history and refuses an empty directory."""

import uuid
from pathlib import Path

import pytest
from temporal_greeting import GreetingWorkflow, compose_greeting
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from hub_common.testing.temporal import replay_directory

pytestmark = pytest.mark.asyncio(loop_scope="session")

TASK_QUEUE = "test-replay"


async def test_replay_directory_replays_a_recorded_history(
    time_skipping_env: WorkflowEnvironment, tmp_path: Path
) -> None:
    client = time_skipping_env.client
    workflow_id = f"test.greeting.{uuid.uuid4()}"
    async with Worker(
        client, task_queue=TASK_QUEUE, workflows=[GreetingWorkflow], activities=[compose_greeting]
    ):
        handle = await client.start_workflow(
            GreetingWorkflow.run, "hub", id=workflow_id, task_queue=TASK_QUEUE
        )
        await handle.result()
    history = await handle.fetch_history()
    (tmp_path / f"{workflow_id}.json").write_text(history.to_json(), encoding="utf-8")

    replayed = await replay_directory(tmp_path, [GreetingWorkflow])

    assert replayed == 1


async def test_replay_directory_fails_when_there_is_no_history(tmp_path: Path) -> None:
    with pytest.raises(pytest.fail.Exception, match="no workflow history"):
        await replay_directory(tmp_path, [GreetingWorkflow])
