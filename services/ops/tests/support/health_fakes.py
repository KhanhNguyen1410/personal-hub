"""In-memory stand-ins for the ports of the health check."""

from collections.abc import Sequence
from datetime import datetime

from ops.application.errors import ProbeUnavailable
from ops.domain.health import ComponentStatus


class FakeWorkers:
    """`polls` is what Temporal knows: queue -> last poll. `down` is Temporal itself."""

    def __init__(self, polls: dict[str, datetime | None], *, down: bool = False) -> None:
        self.polls = polls
        self.down = down

    async def last_poll(self, task_queue: str) -> datetime | None:
        if self.down:
            message = "Temporal did not answer"
            raise ProbeUnavailable(message)
        return self.polls.get(task_queue)


class FakeServices:
    def __init__(self, ready: set[str]) -> None:
        self.ready = ready

    async def is_ready(self, component: str) -> bool:
        return component in self.ready


class MemoryStatuses:
    def __init__(self) -> None:
        self.rows: dict[str, ComponentStatus] = {}

    async def read(self) -> dict[str, ComponentStatus]:
        return dict(self.rows)

    async def save(self, statuses: Sequence[ComponentStatus]) -> None:
        self.rows |= {status.component: status for status in statuses}
