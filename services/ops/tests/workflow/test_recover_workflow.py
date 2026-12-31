"""`RecoverWorkflow` and `HealthCheckWorkflow` with fake activities."""

import asyncio
import uuid
from datetime import timedelta

import pytest
from recovery_world import APPROVAL_ID, RecoveryWorld, Reply
from temporalio.client import WorkflowExecutionStatus
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from ops.adapters.temporal.workflows import (
    RUN_TIMEOUT,
    HealthCheckInput,
    HealthCheckWorkflow,
    RecoverInput,
    RecoverWorkflow,
    recover_workflow_id,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

SIX_HOURS = timedelta(hours=6)
RECOVER = RecoverInput(
    service="learning-worker",
    detail="no poller",
    since="2026-12-30T07:00:00+00:00",
    approval_ttl_seconds=3600,
    ask_again_seconds=int(SIX_HOURS.total_seconds()),
)


async def recover(env: WorkflowEnvironment, world: RecoveryWorld) -> tuple[str, timedelta]:
    """The outcome, and how long the workflow took on the server's clock."""
    name = f"recover-{uuid.uuid4().hex[:8]}"
    async with Worker(
        env.client,
        task_queue=name,
        workflows=[RecoverWorkflow],
        activities=world.activities(),
    ):
        handle = await env.client.start_workflow(
            RecoverWorkflow.run, RECOVER, id=name, task_queue=name
        )
        if "lost-timeout" in world.replies:
            # WATCH: time-skipping server không tự nhảy giờ khi có activity đang chạy: chỉ chờ
            # `result()` thì mất đủ 200 giây thật. Phải tự đẩy đồng hồ qua hạn của activity.
            async with asyncio.TaskGroup() as group:
                waiting = group.create_task(handle.result())
                await world.hanging.wait()
                await env.sleep(RUN_TIMEOUT)
            result = waiting.result()
        else:
            result = await handle.result()
        ran = await handle.describe()
    assert ran.close_time is not None
    return result, ran.close_time - ran.start_time


async def test_an_approved_restart_is_recorded(time_skipping_env: WorkflowEnvironment) -> None:
    world = RecoveryWorld()

    result, _ = await recover(time_skipping_env, world)

    assert result == "restarted"
    assert world.statuses() == [("restarting", False), ("restarted", True)]
    assert world.updates[0].approval_id == APPROVAL_ID
    [incident], [order] = world.incidents, world.orders
    assert (incident.service, incident.detail) == ("learning-worker", "no poller")
    assert (order.service, order.approval_id) == ("learning-worker", APPROVAL_ID)
    assert {update.incident_id for update in world.updates} == {incident.incident_id}
    assert [note.severity for note in world.sent] == ["info"]


async def test_the_request_says_what_is_wrong(time_skipping_env: WorkflowEnvironment) -> None:
    """`hub_restart` on the host reads `kind` and `details.service` again (ADR-022)."""
    world = RecoveryWorld()

    await recover(time_skipping_env, world)

    [asked] = world.approvals
    assert (asked.kind, asked.ttl_seconds) == ("ops.restart-service", 3600)
    assert asked.details == {
        "service": "learning-worker",
        "problem": "no poller",
        "since": "2026-12-30T07:00:00+00:00",
    }


async def test_a_rejected_request_restarts_nothing(time_skipping_env: WorkflowEnvironment) -> None:
    world = RecoveryWorld(decision="rejected")

    result, _ = await recover(time_skipping_env, world)

    assert result == "declined"
    assert world.orders == []
    assert world.statuses() == [("declined", False), ("declined", True)]


async def test_an_expired_request_restarts_nothing(time_skipping_env: WorkflowEnvironment) -> None:
    world = RecoveryWorld(decision="pending")

    result, _ = await recover(time_skipping_env, world)

    assert result == "expired"
    assert world.orders == []


async def test_a_service_that_came_back_is_not_restarted(
    time_skipping_env: WorkflowEnvironment,
) -> None:
    world = RecoveryWorld(down=False)

    result, _ = await recover(time_skipping_env, world)

    assert result == "recovered"
    assert world.orders == []
    assert world.statuses()[-1] == ("recovered", True)


async def test_a_busy_server_is_asked_again(time_skipping_env: WorkflowEnvironment) -> None:
    world = RecoveryWorld(replies=["busy", "busy", "restarted"])

    result, took = await recover(time_skipping_env, world)

    assert result == "restarted"
    assert len(world.orders) == 3
    assert took >= timedelta(minutes=2)


async def test_a_server_that_stays_busy_is_given_up(time_skipping_env: WorkflowEnvironment) -> None:
    world = RecoveryWorld(replies=["busy"] * 9)

    result, _ = await recover(time_skipping_env, world)

    assert result == "failed"
    assert len(world.orders) == 5


@pytest.mark.parametrize("reply", ["lost-error", "lost-timeout"])
@pytest.mark.parametrize(("restart_works", "outcome"), [(True, "restarted"), (False, "failed")])
async def test_a_lost_answer_never_restarts_twice(
    time_skipping_env: WorkflowEnvironment, reply: Reply, *, restart_works: bool, outcome: str
) -> None:
    world = RecoveryWorld(replies=[reply, "restarted"], restart_works=restart_works)

    result, _ = await recover(time_skipping_env, world)

    assert result == outcome
    assert len(world.orders) == 1


async def test_a_service_that_came_back_after_a_refusal_was_not_restarted(
    time_skipping_env: WorkflowEnvironment,
) -> None:
    world = RecoveryWorld(replies=["refused"], back_after_looks=3)

    result, _ = await recover(time_skipping_env, world)

    assert result == "recovered"
    assert len(world.orders) == 1


async def test_a_failed_restart_is_told(time_skipping_env: WorkflowEnvironment) -> None:
    world = RecoveryWorld(replies=["failed"], restart_works=False)

    result, _ = await recover(time_skipping_env, world)

    assert result == "failed"
    [note] = world.sent
    assert (note.event, note.severity) == ("ops.recovery", "critical")
    assert "learning-worker" in note.title


async def test_a_declined_service_is_not_asked_about_again_for_six_hours(
    time_skipping_env: WorkflowEnvironment,
) -> None:
    """While this run lives, its workflow id keeps the next check from starting another."""
    world = RecoveryWorld(decision="rejected")

    _, took = await recover(time_skipping_env, world)

    assert SIX_HOURS <= took < SIX_HOURS + timedelta(minutes=10)
    assert len(world.approvals) == 1


async def test_a_declined_service_that_is_back_ends_the_wait(
    time_skipping_env: WorkflowEnvironment,
) -> None:
    world = RecoveryWorld(decision="rejected", back_after_looks=2)

    result, took = await recover(time_skipping_env, world)

    assert result == "declined"
    assert took < timedelta(minutes=20)
    assert world.statuses()[-1] == ("declined", True)


async def test_a_request_core_refuses_does_not_open_an_incident_every_minute(
    time_skipping_env: WorkflowEnvironment,
) -> None:
    world = RecoveryWorld(decision="refused-by-core")

    result, took = await recover(time_skipping_env, world)

    assert result == "failed"
    assert world.orders == []
    assert took >= SIX_HOURS


async def test_two_checks_start_one_recovery(local_temporal_env: WorkflowEnvironment) -> None:
    # WATCH: server thật, không phải time-skipping: child ABANDON xong sau cha làm kẹt đồng hồ của
    # time-skipping server (xem `ops_fakes.finish` ở trading).
    client, name = local_temporal_env.client, f"check-{uuid.uuid4().hex[:8]}"
    world = RecoveryWorld(decision="pending")
    child = client.get_workflow_handle(recover_workflow_id("learning-worker"))
    async with Worker(
        client,
        task_queue=name,
        workflows=[HealthCheckWorkflow, RecoverWorkflow],
        activities=world.activities(),
    ):
        started = [
            await client.execute_workflow(
                HealthCheckWorkflow.run,
                HealthCheckInput(approval_ttl_seconds=3600, ask_again_seconds=21_600),
                id=f"{name}-{n}",
                task_queue=name,
            )
            for n in range(2)
        ]
        await world.asked.wait()
        alive = (await child.describe()).status
        await child.terminate()

    assert started == [["learning-worker"], []]
    assert alive == WorkflowExecutionStatus.RUNNING  # it outlives the check that started it
    assert len(world.incidents) == 1
