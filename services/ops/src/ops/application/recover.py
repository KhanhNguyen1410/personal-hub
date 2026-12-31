"""The steps of a recovery. `RecoverWorkflow` puts them in order; each one does one thing."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from ops.application.check_health import Clock
from ops.application.components import TASK_QUEUES, Component
from ops.application.errors import IncidentAlreadyOpen
from ops.application.incidents import IncidentStatus, NewIncident, RunResult
from ops.application.ports import IncidentWriter, PlaybookRunner, RunStore, WorkerProbe
from ops.domain.health import ComponentStatus, is_polling
from ops.domain.playbooks import Playbook, RestartableService, allow


def down_services(statuses: Sequence[ComponentStatus]) -> list[ComponentStatus]:
    """The dead ones that `ops` may ask to restart; the others are only shown and told."""
    restartable = {service.value for service in RestartableService}
    return [s for s in statuses if not s.healthy and s.component in restartable]


@dataclass(frozen=True, slots=True, kw_only=True)
class OpenIncident:
    incidents: IncidentWriter
    clock: Clock

    async def __call__(
        self, incident_id: uuid.UUID, *, component: str, detail: str, workflow_id: str
    ) -> None:
        incident = NewIncident(
            id=incident_id,
            component=component,
            detail=detail,
            workflow_id=workflow_id,
            opened_at=self.clock(),
        )
        try:
            await self.incidents.open(incident)
        except IncidentAlreadyOpen:
            # WATCH: mỗi service chỉ có một RecoverWorkflow đang chạy (theo workflow id), nên sự cố
            # đang mở kia là của một workflow đã chết giữa chừng. Không đóng nó thì service này
            # không bao giờ được phục hồi nữa.
            await self.incidents.abandon(component, incident.opened_at)
            await self.incidents.open(incident)


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordIncident:
    incidents: IncidentWriter
    clock: Clock

    async def __call__(
        self,
        incident_id: uuid.UUID,
        status: IncidentStatus,
        *,
        approval_id: uuid.UUID | None,
        closed: bool,
    ) -> None:
        closed_at = self.clock() if closed else None
        await self.incidents.record(
            incident_id, status, approval_id=approval_id, closed_at=closed_at
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class IsDown:
    """Asks Temporal now; the stored statuses may be a minute old.

    Raises `ProbeUnavailable` when Temporal does not answer.
    """

    workers: WorkerProbe
    clock: Clock

    async def __call__(self, service: str) -> bool:
        last_poll = await self.workers.last_poll(TASK_QUEUES[Component(service)])
        return not is_polling(last_poll, self.clock())


@dataclass(frozen=True, slots=True, kw_only=True)
class RunPlaybook:
    """Ask the host once. The run is written first, so a lost answer still leaves a trace."""

    runner: PlaybookRunner
    runs: RunStore
    clock: Clock

    async def __call__(
        self, incident_id: uuid.UUID, *, service: str, approval_id: str
    ) -> RunResult:
        request = allow(Playbook.RESTART_SERVICE.value, service, approval_id)
        run_id = uuid.uuid4()
        await self.runs.start(run_id, incident_id, request, self.clock())
        result = await self.runner.run(request)
        await self.runs.finish(run_id, result, self.clock())
        return result
