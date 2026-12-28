"""`request_approval`: the DB decides, the signal only wakes the workflow (decision #9)."""

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from approval_probe import (
    APPROVAL_ID,
    ApprovalProbeWorkflow,
    ApprovalResultProbeWorkflow,
    FakeCore,
)
from temporalio.client import WorkflowHandle
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from hub_common.temporal.approval import SIGNAL, ApprovalOutcome, ApprovalResult

pytestmark = pytest.mark.asyncio(loop_scope="session")

TASK_QUEUE = "test-approval-gate"


@pytest.fixture
def core() -> FakeCore:
    return FakeCore()


# WATCH: fixture async phải cùng event loop (session) với env, nếu không client treo im lặng.
@pytest_asyncio.fixture(loop_scope="session")
async def probe(
    time_skipping_env: WorkflowEnvironment, core: FakeCore
) -> AsyncIterator[WorkflowHandle[ApprovalProbeWorkflow, ApprovalOutcome]]:
    client = time_skipping_env.client
    async with Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[ApprovalProbeWorkflow],
        activities=core.activities(),
    ):
        handle = await client.start_workflow(
            ApprovalProbeWorkflow.run, id=f"test.probe.{uuid.uuid4()}", task_queue=TASK_QUEUE
        )
        await core.is_created.wait()
        yield handle


async def test_creates_the_approval_with_ttl_and_a_unique_key(
    probe: WorkflowHandle[ApprovalProbeWorkflow, ApprovalOutcome], core: FakeCore
) -> None:
    await probe.signal(SIGNAL, APPROVAL_ID)
    core.reads.append("approved")
    await probe.result()

    request = core.created[0]
    assert (request.kind, request.ttl_seconds, request.workflow_id) == ("probe", 7200, probe.id)
    assert request.idempotency_key.startswith(f"{probe.id}:")


async def test_signal_wakes_and_the_database_decides(
    probe: WorkflowHandle[ApprovalProbeWorkflow, ApprovalOutcome], core: FakeCore
) -> None:
    core.reads.append("rejected")

    await probe.signal(SIGNAL, APPROVAL_ID)

    assert await probe.result() == ApprovalOutcome.REJECTED
    assert core.expire_calls == 0


async def test_no_decision_expires_at_the_deadline(
    probe: WorkflowHandle[ApprovalProbeWorkflow, ApprovalOutcome], core: FakeCore
) -> None:
    assert await probe.result() == ApprovalOutcome.EXPIRED
    assert (core.read_calls, core.expire_calls) == (0, 1)


async def test_decision_wins_over_expiry_when_the_signal_was_lost(
    probe: WorkflowHandle[ApprovalProbeWorkflow, ApprovalOutcome], core: FakeCore
) -> None:
    core.expire_status = "approved"  # core decided, but its signal never arrived

    assert await probe.result() == ApprovalOutcome.APPROVED


async def test_wake_up_before_the_commit_keeps_waiting(
    probe: WorkflowHandle[ApprovalProbeWorkflow, ApprovalOutcome], core: FakeCore
) -> None:
    core.reads.extend(["pending", "approved"])

    await probe.signal(SIGNAL, APPROVAL_ID)
    await core.was_read.wait()  # read "pending": the commit is not visible yet
    await probe.signal(SIGNAL, APPROVAL_ID)

    assert await probe.result() == ApprovalOutcome.APPROVED
    assert core.expire_calls == 0


async def test_signal_for_another_approval_is_ignored(
    probe: WorkflowHandle[ApprovalProbeWorkflow, ApprovalOutcome], core: FakeCore
) -> None:
    await probe.signal(SIGNAL, str(uuid.uuid4()))

    assert await probe.result() == ApprovalOutcome.EXPIRED
    assert core.read_calls == 0


async def test_core_down_at_the_deadline_still_expires_once_it_is_back(
    probe: WorkflowHandle[ApprovalProbeWorkflow, ApprovalOutcome], core: FakeCore
) -> None:
    core.expire_failures = 15  # several minutes of retries

    assert await probe.result() == ApprovalOutcome.EXPIRED
    assert core.expire_calls == 16


async def test_malformed_signal_is_ignored_instead_of_failing_the_workflow(
    probe: WorkflowHandle[ApprovalProbeWorkflow, ApprovalOutcome], core: FakeCore
) -> None:
    # A failing signal handler would fail every replay of this history: the workflow would be stuck.
    await probe.signal(SIGNAL, "not-a-uuid")
    core.reads.append("approved")
    await probe.signal(SIGNAL, APPROVAL_ID)

    assert await probe.result() == ApprovalOutcome.APPROVED


async def test_the_result_names_the_approval_core_created(
    time_skipping_env: WorkflowEnvironment, core: FakeCore
) -> None:
    core.expire_status = "approved"
    client = time_skipping_env.client
    async with Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[ApprovalResultProbeWorkflow],
        activities=core.activities(),
    ):
        result = await client.execute_workflow(
            ApprovalResultProbeWorkflow.run,
            id=f"test.probe.{uuid.uuid4()}",
            task_queue=TASK_QUEUE,
        )

    assert result == ApprovalResult(id=APPROVAL_ID, outcome=ApprovalOutcome.APPROVED)


async def test_request_approval_still_returns_only_the_outcome(
    probe: WorkflowHandle[ApprovalProbeWorkflow, ApprovalOutcome], core: FakeCore
) -> None:
    core.expire_status = "approved"

    assert await probe.result() is ApprovalOutcome.APPROVED
