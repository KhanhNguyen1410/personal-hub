"""In-memory stand-ins for the ports of the recovery use cases."""

import uuid
from collections.abc import Callable
from datetime import datetime

from ops.application.errors import IncidentAlreadyOpen
from ops.application.incidents import IncidentStatus, NewIncident, RunResult, RunStatus
from ops.domain.playbooks import PlaybookRequest


class MemoryIncidents:
    """`open` allows one open incident per component, as the index in Postgres does."""

    def __init__(self) -> None:
        self.open_ids: dict[str, uuid.UUID] = {}
        self.abandoned: list[str] = []
        self.records: list[tuple[uuid.UUID, IncidentStatus, uuid.UUID | None, bool]] = []

    async def open(self, incident: NewIncident) -> None:
        if self.open_ids.setdefault(incident.component, incident.id) != incident.id:
            raise IncidentAlreadyOpen(incident.component)

    async def abandon(self, component: str, _: datetime) -> None:
        self.abandoned.append(component)
        self.open_ids.pop(component, None)

    async def record(
        self,
        incident_id: uuid.UUID,
        status: IncidentStatus,
        *,
        approval_id: uuid.UUID | None,
        closed_at: datetime | None,
    ) -> None:
        self.records.append((incident_id, status, approval_id, closed_at is not None))


class MemoryRuns:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, RunResult] = {}

    async def start(
        self, run_id: uuid.UUID, _incident: uuid.UUID, _request: PlaybookRequest, _now: datetime
    ) -> None:
        self.rows[run_id] = RunResult(status=RunStatus.RUNNING)

    async def finish(self, run_id: uuid.UUID, result: RunResult, _: datetime) -> None:
        self.rows[run_id] = result


class FakeRunner:
    """Answers `answer`, after calling `on_run` with what it was asked."""

    def __init__(self, answer: RunResult, on_run: Callable[[], None] = lambda: None) -> None:
        self.answer = answer
        self.on_run = on_run
        self.requests: list[PlaybookRequest] = []

    async def run(self, request: PlaybookRequest) -> RunResult:
        self.requests.append(request)
        self.on_run()
        return self.answer
