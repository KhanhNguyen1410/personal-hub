"""`SyncWorkflow`: one sync activity, then one notification per note it returned."""

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from ops_fakes import FakeSync, Notifier, finish, note
from temporalio.client import WorkflowHandle
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from trading.adapters.temporal.ops_activities import SyncReportDTO
from trading.adapters.temporal.ops_workflows import NotifyWorkflow, SyncResult, SyncWorkflow

pytestmark = pytest.mark.asyncio(loop_scope="session")

TASK_QUEUE = "test-sync"


@pytest_asyncio.fixture(loop_scope="session")
async def env(time_skipping_env: WorkflowEnvironment) -> AsyncIterator[tuple[FakeSync, Notifier]]:
    sync, notifier = FakeSync(), Notifier()
    async with Worker(
        time_skipping_env.client,
        task_queue=TASK_QUEUE,
        workflows=[SyncWorkflow, NotifyWorkflow],
        activities=[*sync.activities(), *notifier.activities()],
    ):
        yield sync, notifier


async def start_sync(
    time_skipping_env: WorkflowEnvironment,
) -> WorkflowHandle[SyncWorkflow, SyncResult]:
    return await time_skipping_env.client.start_workflow(
        SyncWorkflow.run, id=f"test.sync.{uuid.uuid4()}", task_queue=TASK_QUEUE
    )


async def test_sync_reports_the_closed_count_and_notifies_each_note(
    time_skipping_env: WorkflowEnvironment, env: tuple[FakeSync, Notifier]
) -> None:
    sync, notifier = env
    sync.report = SyncReportDTO(
        closed=1,
        notes=[
            note("Đã đóng lệnh BTCUSDT, PnL -50", "info"),
            note("Kiểm tra tay", "critical"),
        ],
    )

    result = await finish(time_skipping_env, await start_sync(time_skipping_env))

    assert result.closed == 1
    assert [(n.title, n.severity) for n in notifier.sent] == [
        ("Đã đóng lệnh BTCUSDT, PnL -50", "info"),
        ("Kiểm tra tay", "critical"),
    ]


async def test_sync_with_nothing_to_report_sends_nothing(
    time_skipping_env: WorkflowEnvironment, env: tuple[FakeSync, Notifier]
) -> None:
    _, notifier = env

    result = await (await start_sync(time_skipping_env)).result()

    assert result.closed == 0
    assert notifier.sent == []


async def test_sync_retries_the_activity_when_the_exchange_is_briefly_down(
    time_skipping_env: WorkflowEnvironment, env: tuple[FakeSync, Notifier]
) -> None:
    sync, _ = env
    sync.failures = 2

    result = await (await start_sync(time_skipping_env)).result()

    assert (result.closed, sync.calls["sync_account"]) == (0, 3)


async def test_sync_ends_at_once_while_core_is_down_and_the_note_arrives_later(
    time_skipping_env: WorkflowEnvironment, env: tuple[FakeSync, Notifier]
) -> None:
    # Overlap is SKIP: a run waiting for core would stop every later sync (code review C1).
    sync, notifier = env
    sync.report = SyncReportDTO(closed=1, notes=[note("Kiểm tra tay", "critical")])
    notifier.down = True

    handle = await start_sync(time_skipping_env)
    result = await handle.result()
    description = await handle.describe()
    notifier.down = False
    await finish(time_skipping_env, handle)

    assert result.closed == 1
    assert description.close_time is not None
    assert (description.close_time - description.start_time).total_seconds() < 30
    assert [n.title for n in notifier.sent] == ["Kiểm tra tay"]


async def test_a_lost_note_fails_only_the_child_and_the_notes_after_it_still_go(
    time_skipping_env: WorkflowEnvironment, env: tuple[FakeSync, Notifier]
) -> None:
    sync, notifier = env
    sync.report = SyncReportDTO(closed=0, notes=[note("bad"), note("Kiểm tra tay", "critical")])
    notifier.refused = {"bad"}

    result = await finish(time_skipping_env, await start_sync(time_skipping_env), notes_lost=True)

    assert result.closed == 0  # the sync itself completed
    assert [n.title for n in notifier.sent] == ["Kiểm tra tay"]
