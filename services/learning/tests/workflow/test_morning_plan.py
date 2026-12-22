"""`MorningPlanWorkflow` on a time-skipping server, with fake activities (spec §9, P3)."""

import uuid
from collections.abc import AsyncIterator, Callable, Coroutine
from typing import Any

import pytest
import pytest_asyncio
from approval_probe import APPROVAL_ID, FakeCore
from morning_fakes import FakeLearning
from temporalio.client import WorkflowHandle
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from hub_common.temporal.approval import SIGNAL, ApprovalOutcome
from learning.adapters.temporal.workflows import MorningPlanResult, MorningPlanWorkflow
from learning.domain.planning import KEEP_DATES, NO_TASKS

pytestmark = pytest.mark.asyncio(loop_scope="session")

TASK_QUEUE = "test-morning-plan"
Handle = WorkflowHandle[MorningPlanWorkflow, MorningPlanResult]
Start = Callable[[], Coroutine[Any, Any, Handle]]


@pytest.fixture
def learning() -> FakeLearning:
    return FakeLearning()


@pytest.fixture
def core() -> FakeCore:
    return FakeCore()


@pytest_asyncio.fixture(loop_scope="session")
async def start(
    time_skipping_env: WorkflowEnvironment, learning: FakeLearning, core: FakeCore
) -> AsyncIterator[Start]:
    client = time_skipping_env.client

    async def run() -> Handle:
        return await client.start_workflow(
            MorningPlanWorkflow.run,
            id=f"test.morning-plan.{uuid.uuid4()}",
            task_queue=TASK_QUEUE,
        )

    async with Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[MorningPlanWorkflow],
        activities=[*learning.activities(), *core.activities()],
    ):
        yield run


async def test_no_due_tasks_sends_one_message_and_no_approval(
    start: Start, learning: FakeLearning, core: FakeCore
) -> None:
    result = await (await start()).result()

    assert [n.body for n in learning.notifications] == [NO_TASKS]
    assert (result.notified, result.approval, core.created) == (True, None, [])


async def test_due_today_only_needs_no_approval(
    start: Start, learning: FakeLearning, core: FakeCore
) -> None:
    learning.days_late = [0]

    result = await (await start()).result()

    assert (result.approval, core.created) == (None, [])


async def test_overdue_tasks_request_approval_with_two_hour_ttl(
    start: Start, learning: FakeLearning, core: FakeCore
) -> None:
    learning.days_late = [2, 1, 0]

    await (await start()).result()

    request = core.created[0]
    assert (request.title, request.ttl_seconds) == ("Dời 2 task quá hạn sang hôm nay", 7200)


async def test_approved_reschedules_overdue_tasks(
    start: Start, learning: FakeLearning, core: FakeCore
) -> None:
    learning.days_late = [3, 0]
    core.reads.append("approved")
    handle = await start()
    await core.is_created.wait()

    await handle.signal(SIGNAL, APPROVAL_ID)

    result = await handle.result()
    request = learning.reschedules[0]
    assert (request.task_ids, request.to) == (learning.overdue_ids(), result.date)
    assert (result.approval, result.rescheduled) == (ApprovalOutcome.APPROVED, 1)


async def test_no_decision_expires_and_keeps_dates(
    start: Start, learning: FakeLearning, core: FakeCore
) -> None:
    learning.days_late = [1]

    result = await (await start()).result()

    assert (result.approval, result.rescheduled, learning.reschedules) == (
        ApprovalOutcome.EXPIRED,
        0,
        [],
    )
    assert learning.notifications[-1].body == KEEP_DATES
    assert core.expire_calls == 1


async def test_rejected_keeps_dates(start: Start, learning: FakeLearning, core: FakeCore) -> None:
    learning.days_late = [1]
    core.reads.append("rejected")
    handle = await start()
    await core.is_created.wait()

    await handle.signal(SIGNAL, APPROVAL_ID)

    assert (await handle.result()).approval == ApprovalOutcome.REJECTED
    assert learning.reschedules == []


async def test_decision_wins_over_expiry_when_signal_was_lost(
    start: Start, learning: FakeLearning, core: FakeCore
) -> None:
    learning.days_late = [1]
    core.expire_status = "approved"

    result = await (await start()).result()

    assert (result.approval, result.rescheduled) == (ApprovalOutcome.APPROVED, 1)


async def test_wake_up_before_commit_keeps_waiting(
    start: Start, learning: FakeLearning, core: FakeCore
) -> None:
    learning.days_late = [1]
    core.reads.extend(["pending", "approved"])
    handle = await start()
    await core.is_created.wait()

    await handle.signal(SIGNAL, APPROVAL_ID)
    await core.was_read.wait()
    await handle.signal(SIGNAL, APPROVAL_ID)

    assert (await handle.result()).approval == ApprovalOutcome.APPROVED
    assert core.expire_calls == 0


async def test_duplicate_signal_does_not_reschedule_twice(
    start: Start, learning: FakeLearning, core: FakeCore
) -> None:
    learning.days_late = [1]
    core.reads.extend(["approved", "approved"])
    handle = await start()
    await core.is_created.wait()

    await handle.signal(SIGNAL, APPROVAL_ID)
    await handle.signal(SIGNAL, APPROVAL_ID)

    assert (await handle.result()).rescheduled == 1
    assert len(learning.reschedules) == 1


async def test_activity_failure_retries_per_policy(start: Start, learning: FakeLearning) -> None:
    learning.notify_failures = 2

    result = await (await start()).result()

    assert (result.notified, learning.notify_attempts) == (True, 3)


async def test_core_down_for_minutes_at_seven_delays_but_keeps_the_plan(
    start: Start, learning: FakeLearning
) -> None:
    # 20 failed attempts with backoff ≈ a quarter of an hour of core being down.
    learning.notify_failures = 20

    result = await (await start()).result()

    assert (result.notified, learning.notify_attempts) == (True, 21)
