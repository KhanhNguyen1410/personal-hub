"""Incidents on a real Postgres, and the routes that show them."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from ops_api import OpsApi
from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import AsyncEngine

from hub_common.db import DatabaseSettings, create_database_engine
from ops.adapters.db.incidents import SqlIncidents
from ops.adapters.db.playbook_runs import SqlPlaybookRuns
from ops.adapters.db.tables import incidents, playbook_runs
from ops.application.errors import IncidentAlreadyOpen
from ops.application.incidents import IncidentStatus, NewIncident, RunResult, RunStatus
from ops.domain.playbooks import Playbook, PlaybookRequest, RestartableService

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 30, 7, 0, tzinfo=UTC)
REQUEST = PlaybookRequest(
    playbook=Playbook.RESTART_SERVICE,
    service=RestartableService.LEARNING_WORKER,
    approval_id=uuid.uuid4(),
)


@pytest.fixture
async def engine(migrated_database: DatabaseSettings) -> AsyncIterator[AsyncEngine]:
    engine = create_database_engine(migrated_database)
    yield engine
    await engine.dispose()


def new_incident(incident_id: uuid.UUID, component: str, at: datetime) -> NewIncident:
    return NewIncident(
        id=incident_id,
        component=component,
        detail="no poller",
        workflow_id=f"ops.recover.{component}",
        opened_at=at,
    )


async def open_incident(
    engine: AsyncEngine, component: str = "learning-worker", at: datetime = NOW
) -> uuid.UUID:
    incident_id = uuid.uuid4()
    await SqlIncidents(engine).open(new_incident(incident_id, component, at))
    return incident_id


async def close(engine: AsyncEngine, incident_id: uuid.UUID) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            update(incidents)
            .where(incidents.c.id == incident_id)
            .values(status="recovered", closed_at=NOW)
        )


async def test_a_second_open_incident_for_the_same_service_is_refused(engine: AsyncEngine) -> None:
    await open_incident(engine)

    with pytest.raises(IncidentAlreadyOpen):
        await open_incident(engine)


async def test_opening_the_same_incident_again_changes_nothing(engine: AsyncEngine) -> None:
    store, incident_id = SqlIncidents(engine), uuid.uuid4()

    for minute in range(2):
        at = NOW + timedelta(minutes=minute)
        await store.open(new_incident(incident_id, "learning-worker", at))

    assert (await store.get(incident_id)).incident.opened_at == NOW


async def test_an_abandoned_incident_is_closed_as_failed(engine: AsyncEngine) -> None:
    store, first = SqlIncidents(engine), await open_incident(engine)
    other = await open_incident(engine, "trading-worker")

    await store.abandon("learning-worker", NOW)

    left = (await store.get(first)).incident
    assert (left.status, left.closed_at) == (IncidentStatus.FAILED, NOW)
    assert (await store.get(other)).incident.closed_at is None


async def test_a_recorded_outcome_keeps_the_approval_and_the_first_closing_time(
    engine: AsyncEngine,
) -> None:
    store, incident_id, approval_id = (
        SqlIncidents(engine),
        await open_incident(engine),
        uuid.uuid4(),
    )
    later = NOW + timedelta(minutes=1)

    await store.record(
        incident_id, IncidentStatus.RESTARTING, approval_id=approval_id, closed_at=None
    )
    await store.record(incident_id, IncidentStatus.RESTARTED, approval_id=None, closed_at=NOW)
    await store.record(incident_id, IncidentStatus.RESTARTED, approval_id=None, closed_at=later)

    found = (await store.get(incident_id)).incident
    assert (found.status, found.approval_id) == (IncidentStatus.RESTARTED, approval_id)
    assert found.closed_at == NOW


async def test_a_run_goes_from_running_to_its_answer(engine: AsyncEngine) -> None:
    incidents_, runs = SqlIncidents(engine), SqlPlaybookRuns(engine)
    incident_id, run_id = await open_incident(engine), uuid.uuid4()

    await runs.start(run_id, incident_id, REQUEST, NOW)
    [before] = (await incidents_.get(incident_id)).runs
    await runs.finish(run_id, RunResult(status=RunStatus.REFUSED, reason="not-approved"), NOW)
    [after] = (await incidents_.get(incident_id)).runs

    assert (before.status, before.finished_at) == (RunStatus.RUNNING, None)
    assert (after.status, after.reason, after.finished_at) == (
        RunStatus.REFUSED,
        "not-approved",
        NOW,
    )


async def test_a_run_without_an_answer_does_not_look_busy_for_ever(engine: AsyncEngine) -> None:
    """`ops-worker` died after it sent the request: nobody else will finish that row."""
    store, runs = SqlIncidents(engine), SqlPlaybookRuns(engine)
    incident_id = await open_incident(engine)
    answered, lost = uuid.uuid4(), uuid.uuid4()
    await runs.start(answered, incident_id, REQUEST, NOW)
    await runs.finish(answered, RunResult(status=RunStatus.BUSY, reason="deploy-running"), NOW)
    await runs.start(lost, incident_id, REQUEST, NOW + timedelta(minutes=1))

    later = NOW + timedelta(minutes=5)
    await store.record(incident_id, IncidentStatus.RESTARTED, approval_id=None, closed_at=later)

    first, second = (await store.get(incident_id)).runs
    assert (first.status, first.reason) == (RunStatus.BUSY, "deploy-running")
    assert (second.status, second.reason) == (RunStatus.FAILED, "no-answer")


async def test_another_service_may_have_an_incident_of_its_own(engine: AsyncEngine) -> None:
    first = await open_incident(engine)

    assert await open_incident(engine, "trading-worker") != first


async def test_a_closed_incident_leaves_room_for_the_next(engine: AsyncEngine) -> None:
    first = await open_incident(engine)
    await close(engine, first)

    assert await open_incident(engine) != first


async def test_incidents_are_paged_newest_first(api: OpsApi, engine: AsyncEngine) -> None:
    made = []
    for minute in range(3):
        made.append(await open_incident(engine, at=NOW + timedelta(minutes=minute)))
        await close(engine, made[-1])

    first = (await api.client.get("/v1/incidents?limit=2", headers=api.auth())).json()
    cursor = first["next_cursor"]
    second = await api.client.get(
        "/v1/incidents", params={"limit": 2, "cursor": cursor}, headers=api.auth()
    )

    assert [i["id"] for i in first["items"]] == [str(made[2]), str(made[1])]
    assert [i["id"] for i in second.json()["items"]] == [str(made[0])]
    assert second.json()["next_cursor"] is None


async def test_an_incident_shows_the_restarts_that_were_tried(
    api: OpsApi, engine: AsyncEngine
) -> None:
    incident_id = await open_incident(engine)
    approval_id = uuid.uuid4()
    async with engine.begin() as conn:
        for minute, status in enumerate(["busy", "restarted"]):
            await conn.execute(
                insert(playbook_runs).values(
                    id=uuid.uuid4(),
                    incident_id=incident_id,
                    playbook="restart_service",
                    service="learning-worker",
                    approval_id=approval_id,
                    requested_at=NOW + timedelta(minutes=minute),
                    status=status,
                )
            )

    body = (await api.client.get(f"/v1/incidents/{incident_id}", headers=api.auth())).json()

    assert (body["component"], body["status"]) == ("learning-worker", "awaiting_approval")
    assert body["closed_at"] is None
    assert [run["status"] for run in body["runs"]] == ["busy", "restarted"]


async def test_an_unknown_incident_is_404(api: OpsApi) -> None:
    response = await api.client.get(f"/v1/incidents/{uuid.uuid4()}", headers=api.auth())

    assert response.status_code == 404
    assert response.json()["type"].endswith("incident-not-found")


async def test_a_broken_cursor_is_400(api: OpsApi) -> None:
    response = await api.client.get("/v1/incidents?cursor=abc", headers=api.auth())

    assert response.status_code == 400


@pytest.mark.parametrize("path", ["/v1/incidents", f"/v1/incidents/{uuid.uuid4()}"])
async def test_incidents_need_the_read_scope(api: OpsApi, path: str) -> None:
    anonymous = await api.client.get(path)
    wrong_scope = await api.client.get(path, headers=api.auth("hub:read"))

    assert (anonymous.status_code, wrong_scope.status_code) == (401, 403)
