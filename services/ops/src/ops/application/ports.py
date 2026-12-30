"""What the use cases need from the outside. The adapters implement these."""

import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Protocol

from ops.application.incidents import Incident, IncidentDetail
from ops.application.paging import Keyset, Page
from ops.domain.health import ComponentStatus


class WorkerProbe(Protocol):
    async def last_poll(self, task_queue: str) -> datetime | None:
        """When a worker last asked `task_queue` for work, or None if no worker is known.

        A worker takes workflow tasks and activities apart; the older of the two counts, and one
        that nobody takes makes the answer None. Raises `ProbeUnavailable` if Temporal is silent.
        """
        ...


class ServiceProbe(Protocol):
    async def is_ready(self, component: str) -> bool:
        """Whether the service says it can work. No answer in time is a no."""
        ...


class StatusStore(Protocol):
    async def read(self) -> Mapping[str, ComponentStatus]:
        """The last status of every component ever checked, by name."""
        ...

    async def save(self, statuses: Sequence[ComponentStatus]) -> None:
        """Replace the status of these components, all or none."""
        ...


class IncidentReader(Protocol):
    async def list_recent(self, *, limit: int, after: Keyset | None) -> Page[Incident]:
        """Newest first."""
        ...

    async def get(self, incident_id: uuid.UUID) -> IncidentDetail:
        """The incident and its runs, oldest first. Raises `IncidentNotFound`."""
        ...
