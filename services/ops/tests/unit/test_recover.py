"""The use cases behind the activities of `RecoverWorkflow`."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from health_fakes import FakeWorkers
from recover_fakes import FakeRunner, MemoryIncidents, MemoryRuns

from ops.application.errors import ProbeUnavailable
from ops.application.incidents import RunResult, RunStatus
from ops.application.recover import IsDown, OpenIncident, RunPlaybook, down_services
from ops.domain.errors import ServiceNotAllowed
from ops.domain.health import ComponentStatus

NOW = datetime(2026, 12, 30, 7, 0, tzinfo=UTC)
APPROVAL = "8c4f2a5e-9d7b-4c3a-a1e0-f6b2d3c4e5f6"


def status(component: str, *, healthy: bool) -> ComponentStatus:
    return ComponentStatus(
        component=component,
        healthy=healthy,
        misses=0 if healthy else 2,
        detail="ok" if healthy else "no poller",
        checked_at=NOW,
        changed_at=NOW,
    )


def test_only_dead_services_that_may_be_restarted_are_recovered() -> None:
    found = [
        status("core", healthy=False),
        status("learning-worker", healthy=False),
        status("trading-worker", healthy=True),
    ]

    assert [s.component for s in down_services(found)] == ["learning-worker"]


async def test_a_retried_open_keeps_the_incident() -> None:
    incidents, incident_id = MemoryIncidents(), uuid.uuid4()
    open_incident = OpenIncident(incidents=incidents, clock=lambda: NOW)

    for _ in range(2):
        await open_incident(
            incident_id, component="learning-worker", detail="no poller", workflow_id="w"
        )

    assert incidents.open_ids == {"learning-worker": incident_id}
    assert incidents.abandoned == []


async def test_an_incident_left_open_by_a_dead_workflow_makes_room() -> None:
    """Otherwise a terminated workflow would block every later recovery of the service."""
    incidents, new = MemoryIncidents(), uuid.uuid4()
    incidents.open_ids["learning-worker"] = uuid.uuid4()

    await OpenIncident(incidents=incidents, clock=lambda: NOW)(
        new, component="learning-worker", detail="no poller", workflow_id="w"
    )

    assert incidents.abandoned == ["learning-worker"]
    assert incidents.open_ids == {"learning-worker": new}


@pytest.mark.parametrize(
    ("last_poll", "down"),
    [(NOW - timedelta(seconds=52), False), (NOW - timedelta(seconds=121), True), (None, True)],
)
async def test_a_worker_is_down_when_nobody_polled_lately(
    last_poll: datetime | None, *, down: bool
) -> None:
    is_down = IsDown(workers=FakeWorkers({"learning": last_poll}), clock=lambda: NOW)

    assert await is_down("learning-worker") is down


async def test_a_silent_temporal_is_not_a_dead_worker() -> None:
    is_down = IsDown(workers=FakeWorkers({}, down=True), clock=lambda: NOW)

    with pytest.raises(ProbeUnavailable):
        await is_down("learning-worker")


async def test_a_run_is_written_before_it_is_sent() -> None:
    runs = MemoryRuns()
    seen: list[RunStatus] = []
    answer = RunResult(status=RunStatus.RESTARTED)
    runner = FakeRunner(answer, on_run=lambda: seen.extend(r.status for r in runs.rows.values()))

    result = await RunPlaybook(runner=runner, runs=runs, clock=lambda: NOW)(
        uuid.uuid4(), service="learning-worker", approval_id=APPROVAL
    )

    assert seen == [RunStatus.RUNNING]
    assert result == answer
    assert [*runs.rows.values()] == [answer]
    assert [str(r.approval_id) for r in runner.requests] == [APPROVAL]


async def test_a_service_outside_the_whitelist_is_neither_written_nor_sent() -> None:
    runs, runner = MemoryRuns(), FakeRunner(RunResult(status=RunStatus.RESTARTED))

    with pytest.raises(ServiceNotAllowed):
        await RunPlaybook(runner=runner, runs=runs, clock=lambda: NOW)(
            uuid.uuid4(), service="core", approval_id=APPROVAL
        )

    assert (runs.rows, runner.requests) == ({}, [])
