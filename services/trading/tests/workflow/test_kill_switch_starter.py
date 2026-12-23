"""`TemporalKillSwitchStarter`: start by halt id, safe to call again, failures become 503 material.

Carried item (d): only Temporal/RPC trouble is translated into `KillSwitchNotStarted`.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pytest
import pytest_asyncio
from ops_fakes import FakeKill, Notifier, finish
from temporalio.client import Client
from temporalio.service import RPCError, RPCStatusCode
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from hub_common.temporal.client import TemporalUnavailable
from trading.adapters.temporal.ops_workflows import (
    KillSwitchResult,
    KillSwitchWorkflow,
    NotifyWorkflow,
    kill_switch_workflow_id,
)
from trading.adapters.temporal.starter import TemporalKillSwitchStarter
from trading.adapters.temporal.workflows import TASK_QUEUE
from trading.domain.errors import KillSwitchNotStarted

pytestmark = pytest.mark.asyncio(loop_scope="session")

BTC = "BTCUSDT"


@dataclass
class ClientThatFails:
    error: Exception

    async def start_workflow(self, *args: Any, **kwargs: Any) -> Any:  # noqa: ARG002
        raise self.error

    def get_workflow_handle(self, *args: Any, **kwargs: Any) -> Any:  # noqa: ARG002
        raise self.error


def starter_with(client: object) -> TemporalKillSwitchStarter:
    async def factory() -> Client:
        return client  # type: ignore[return-value]

    return TemporalKillSwitchStarter(factory)


@pytest_asyncio.fixture(loop_scope="session")
async def kill(time_skipping_env: WorkflowEnvironment) -> AsyncIterator[FakeKill]:
    fake, notifier = FakeKill(positions={BTC}), Notifier()
    async with Worker(
        time_skipping_env.client,
        task_queue=TASK_QUEUE,
        workflows=[KillSwitchWorkflow, NotifyWorkflow],
        activities=[*fake.activities(), *notifier.activities()],
    ):
        yield fake


@pytest.mark.usefixtures("kill")
async def test_starter_starts_the_kill_switch_workflow_named_by_the_halt_id(
    time_skipping_env: WorkflowEnvironment,
) -> None:
    halt_id = uuid.uuid4()

    async def factory() -> Client:
        return time_skipping_env.client

    workflow_id = await TemporalKillSwitchStarter(factory).start(halt_id)

    handle = time_skipping_env.client.get_workflow_handle(workflow_id, result_type=KillSwitchResult)
    result = await finish(time_skipping_env, handle)
    assert workflow_id == kill_switch_workflow_id(str(halt_id))
    assert (result.closed, result.clean) == ([BTC], True)


async def test_starting_twice_while_it_runs_reuses_the_same_workflow(
    time_skipping_env: WorkflowEnvironment, kill: FakeKill
) -> None:
    kill.gate = asyncio.Event()  # the first run waits inside cancel_all
    halt_id = uuid.uuid4()

    async def factory() -> Client:
        return time_skipping_env.client

    starter = TemporalKillSwitchStarter(factory)
    first = await starter.start(halt_id)
    await kill.started.wait()
    second = await starter.start(halt_id)  # the API called again after a 503

    handle = time_skipping_env.client.get_workflow_handle(first)
    first_run = (await handle.describe()).run_id
    kill.gate.set()
    await finish(time_skipping_env, handle)
    assert first == second
    second_handle = time_skipping_env.client.get_workflow_handle(second)
    assert (await second_handle.describe()).run_id == first_run
    assert kill.calls["kill_cancel_all"] == 2


async def test_starting_again_after_it_finished_runs_it_again(
    time_skipping_env: WorkflowEnvironment, kill: FakeKill
) -> None:
    # A run that ended not clean must be repeatable by calling the API again.
    halt_id = uuid.uuid4()

    async def factory() -> Client:
        return time_skipping_env.client

    starter = TemporalKillSwitchStarter(factory)
    workflow_id = await starter.start(halt_id)
    await finish(time_skipping_env, time_skipping_env.client.get_workflow_handle(workflow_id))
    before = kill.calls["kill_cancel_all"]

    await starter.start(halt_id)
    await finish(time_skipping_env, time_skipping_env.client.get_workflow_handle(workflow_id))

    assert kill.calls["kill_cancel_all"] == before + 2  # a whole second run


@pytest.mark.parametrize(
    "error",
    [
        RPCError("unavailable", RPCStatusCode.UNAVAILABLE, b""),
        RPCError("deadline", RPCStatusCode.DEADLINE_EXCEEDED, b""),
        TemporalUnavailable("no frontend"),
        TimeoutError(),
    ],
    ids=["rpc-unavailable", "rpc-deadline", "cannot-connect", "timeout"],
)
async def test_temporal_trouble_becomes_not_started(error: Exception) -> None:
    starter = starter_with(ClientThatFails(error))

    with pytest.raises(KillSwitchNotStarted) as raised:
        await starter.start(uuid.uuid4())

    assert raised.value.__cause__ is error


async def test_connect_failure_is_not_started_and_asks_again_next_time() -> None:
    attempts = 0

    async def factory() -> Client:
        nonlocal attempts
        attempts += 1
        message = "no frontend"
        raise TemporalUnavailable(message)

    starter = TemporalKillSwitchStarter(factory)

    for _ in range(2):
        with pytest.raises(KillSwitchNotStarted):
            await starter.start(uuid.uuid4())

    assert attempts == 2  # a dead Temporal must not be remembered as a dead client


async def test_a_bug_is_not_swallowed() -> None:
    starter = starter_with(ClientThatFails(ValueError("bug")))

    with pytest.raises(ValueError, match="bug"):
        await starter.start(uuid.uuid4())


async def test_a_connect_that_hangs_is_bounded_and_becomes_not_started() -> None:
    async def factory() -> Client:
        await asyncio.sleep(3600)
        raise AssertionError

    starter = TemporalKillSwitchStarter(factory, timeout=timedelta(milliseconds=50))

    with pytest.raises(KillSwitchNotStarted):
        await asyncio.wait_for(starter.start(uuid.uuid4()), timeout=5)


async def test_is_running_tells_a_running_kill_from_a_finished_one(
    time_skipping_env: WorkflowEnvironment, kill: FakeKill
) -> None:
    kill.gate = asyncio.Event()
    halt_id = uuid.uuid4()

    async def factory() -> Client:
        return time_skipping_env.client

    starter = TemporalKillSwitchStarter(factory)
    assert await starter.is_running(halt_id) is False  # never started

    workflow_id = await starter.start(halt_id)
    await kill.started.wait()
    assert await starter.is_running(halt_id) is True
    kill.gate.set()
    await finish(time_skipping_env, time_skipping_env.client.get_workflow_handle(workflow_id))

    assert await starter.is_running(halt_id) is False


async def test_is_running_cannot_answer_without_temporal() -> None:
    starter = starter_with(ClientThatFails(TimeoutError()))

    with pytest.raises(KillSwitchNotStarted):
        await starter.is_running(uuid.uuid4())
