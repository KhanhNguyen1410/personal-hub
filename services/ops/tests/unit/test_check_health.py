"""One round of checks: ask, compare with the last round, store."""

from datetime import UTC, datetime, timedelta

import pytest
from health_fakes import FakeServices, FakeWorkers, MemoryStatuses

from ops.application.check_health import CheckHealth
from ops.application.components import Component
from ops.application.errors import ProbeUnavailable
from ops.application.queries import GetHealth

NOW = datetime(2026, 12, 30, 7, 0, tzinfo=UTC)
WATCHED = (Component.CORE, Component.LEARNING_WORKER)


class World:
    """Both components are up; a test breaks what it needs."""

    def __init__(self, watched: tuple[Component, ...] = WATCHED) -> None:
        self.now = NOW
        self.workers = FakeWorkers({"learning": NOW})
        self.services = FakeServices({"core"})
        self.statuses = MemoryStatuses()
        self.check = CheckHealth(
            workers=self.workers,
            services=self.services,
            statuses=self.statuses,
            watched=watched,
            clock=lambda: self.now,
        )


async def test_everything_up_is_stored_as_healthy() -> None:
    world = World()

    found = await world.check()

    assert [(s.component, s.healthy, s.detail) for s in found] == [
        ("core", True, "ok"),
        ("learning-worker", True, "ok"),
    ]
    assert world.statuses.rows == {s.component: s for s in found}


async def test_a_worker_that_stops_polling_is_down_after_two_checks() -> None:
    world = World()
    world.now = NOW + timedelta(seconds=184)
    [_, first] = await world.check()
    world.now += timedelta(minutes=1)
    [_, second] = await world.check()

    assert (first.healthy, first.detail) == (True, "last poll 184 s ago")
    assert (second.healthy, second.detail) == (False, "last poll 244 s ago")


async def test_a_queue_without_a_poller_says_so() -> None:
    world = World()
    world.workers.polls = {}

    [_, worker] = await world.check()

    assert (worker.misses, worker.detail) == (1, "no poller")


async def test_a_service_that_is_not_ready_is_a_miss() -> None:
    world = World()
    world.services.ready = set()

    [core, _] = await world.check()

    assert (core.misses, core.detail) == (1, "not ready")


async def test_a_component_that_is_not_watched_is_never_down() -> None:
    world = World(watched=(Component.CORE,))
    world.workers.polls = {}

    for _ in range(3):
        found = await world.check()

    assert [s.component for s in found] == ["core"]
    assert set(world.statuses.rows) == {"core"}


async def test_an_unreachable_temporal_changes_no_status() -> None:
    world = World()
    await world.check()
    before = dict(world.statuses.rows)
    world.workers.down = True
    world.now = NOW + timedelta(minutes=5)

    with pytest.raises(ProbeUnavailable):
        await world.check()

    assert world.statuses.rows == before


async def test_a_retried_check_counts_a_miss_once() -> None:
    """Temporal runs the activity again when its answer was lost after the save."""
    world = World()
    world.workers.polls = {}
    started = world.now
    world.now += timedelta(seconds=1)
    first = await world.check(since=started)
    world.now += timedelta(seconds=5)

    again = await world.check(since=started)

    assert again == first
    assert world.statuses.rows["learning-worker"].misses == 1


async def test_the_next_check_counts_again() -> None:
    world = World()
    world.workers.polls = {}
    await world.check(since=world.now)
    world.now += timedelta(minutes=1)

    [_, worker] = await world.check(since=world.now)

    assert (worker.misses, worker.healthy) == (2, False)


async def test_the_page_shows_only_what_is_watched_now() -> None:
    world = World()
    await world.check()

    view = await GetHealth(statuses=world.statuses, watched=(Component.CORE,))()

    assert [s.component for s in view.components] == ["core"]


async def test_the_page_is_as_old_as_its_oldest_status() -> None:
    world = World()
    await world.check()
    world.now = NOW + timedelta(minutes=10)
    only_core = CheckHealth(
        workers=world.workers,
        services=world.services,
        statuses=world.statuses,
        watched=(Component.CORE,),
        clock=lambda: world.now,
    )
    await only_core()

    view = await GetHealth(statuses=world.statuses, watched=WATCHED)()

    assert view.checked_at == NOW


async def test_the_page_has_no_date_before_the_first_check() -> None:
    view = await GetHealth(statuses=MemoryStatuses(), watched=WATCHED)()

    assert (view.checked_at, view.components) == (None, ())
