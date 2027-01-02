"""Component statuses on a real Postgres."""

from datetime import UTC, datetime, timedelta

import pytest
from health_fakes import FakeServices, FakeWorkers
from ops_api import OpsApi

from hub_common.db import DatabaseSettings, create_database_engine
from ops.adapters.db.statuses import SqlStatuses
from ops.application.check_health import CheckHealth
from ops.application.components import Component

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 30, 7, 0, tzinfo=UTC)


async def check_once(database: DatabaseSettings, now: datetime) -> None:
    """A check by a new process: nothing is kept in memory between two calls."""
    engine = create_database_engine(database)
    try:
        check = CheckHealth(
            workers=FakeWorkers({}),
            services=FakeServices({"core"}),
            statuses=SqlStatuses(engine),
            watched=(Component.CORE, Component.LEARNING_WORKER),
            clock=lambda: now,
        )
        await check()
    finally:
        await engine.dispose()


async def test_statuses_survive_a_restart_of_the_worker(
    api: OpsApi, migrated_database: DatabaseSettings
) -> None:
    down_at = NOW + timedelta(minutes=1)
    await check_once(migrated_database, NOW)
    await check_once(migrated_database, down_at)

    body = (await api.client.get("/v1/health", headers=api.auth())).json()

    assert datetime.fromisoformat(body["checked_at"]) == down_at
    [core, worker] = body["components"]
    assert (core["component"], core["healthy"], core["detail"]) == ("core", True, "ok")
    assert (worker["component"], worker["healthy"]) == ("learning-worker", False)
    assert worker["detail"] == "no poller"
    assert datetime.fromisoformat(worker["changed_at"]) == down_at
