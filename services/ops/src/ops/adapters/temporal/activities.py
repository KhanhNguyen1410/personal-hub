"""Activities of the health check and the recovery: thin, each calls one use case.

Every payload is made of strings and booleans; ids cross Temporal as strings.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from temporalio import activity

from ops.application.check_health import CheckHealth
from ops.application.incidents import IncidentStatus
from ops.application.recover import (
    IsDown,
    OpenIncident,
    RecordIncident,
    RunPlaybook,
    down_services,
)


@dataclass(frozen=True, slots=True, kw_only=True)
class DownService:
    service: str
    problem: str
    since: str  # ISO 8601 with offset


@dataclass(frozen=True, slots=True, kw_only=True)
class OpenIncidentRequest:
    incident_id: str
    service: str
    detail: str
    workflow_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class IncidentUpdate:
    incident_id: str
    status: IncidentStatus
    approval_id: str | None = None
    closed: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class PlaybookOrder:
    incident_id: str
    service: str
    approval_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class PlaybookAnswer:
    status: str  # `RunStatus`, without "running"
    reason: str


@dataclass(frozen=True, slots=True, kw_only=True)
class OpsActivities:
    check: CheckHealth
    open_incident: OpenIncident
    record_incident: RecordIncident
    is_down: IsDown
    run_playbook: RunPlaybook

    def all(self) -> list[Callable[..., Any]]:
        return [
            self.check_components_activity,
            self.open_incident_activity,
            self.record_incident_activity,
            self.is_down_activity,
            self.run_playbook_activity,
        ]

    @activity.defn(name="check_components")
    async def check_components_activity(self) -> list[DownService]:
        # LEARN: scheduled_time giống nhau ở mọi lần thử của một activity, nên nó nhận ra "lượt này
        # đã lưu rồi"; current_attempt_scheduled_time thì đổi theo từng lần thử.
        found = await self.check(since=activity.info().scheduled_time)
        return [
            DownService(service=s.component, problem=s.detail, since=s.changed_at.isoformat())
            for s in down_services(found)
        ]

    @activity.defn(name="open_incident")
    async def open_incident_activity(self, request: OpenIncidentRequest) -> None:
        await self.open_incident(
            uuid.UUID(request.incident_id),
            component=request.service,
            detail=request.detail,
            workflow_id=request.workflow_id,
        )

    @activity.defn(name="record_incident")
    async def record_incident_activity(self, update: IncidentUpdate) -> None:
        await self.record_incident(
            uuid.UUID(update.incident_id),
            update.status,
            approval_id=uuid.UUID(update.approval_id) if update.approval_id else None,
            closed=update.closed,
        )

    @activity.defn(name="is_down")
    async def is_down_activity(self, service: str) -> bool:
        return await self.is_down(service)

    @activity.defn(name="run_playbook")
    async def run_playbook_activity(self, order: PlaybookOrder) -> PlaybookAnswer:
        result = await self.run_playbook(
            uuid.UUID(order.incident_id), service=order.service, approval_id=order.approval_id
        )
        return PlaybookAnswer(status=result.status.value, reason=result.reason)
