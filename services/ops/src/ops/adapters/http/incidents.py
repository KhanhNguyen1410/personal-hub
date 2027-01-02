"""`/v1/incidents`: what went down and what was done, read only."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from hub_common.auth import require_scope
from ops.adapters.http.paging import DEFAULT_LIMIT, LimitQuery, decode_cursor, encode_cursor
from ops.application.incidents import IncidentStatus, RunStatus
from ops.application.ports import IncidentReader

READ = Depends(require_scope("ops:read"))


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    component: str
    status: IncidentStatus
    detail: str
    approval_id: uuid.UUID | None
    opened_at: datetime
    closed_at: datetime | None


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    playbook: str
    service: str
    status: RunStatus
    reason: str | None
    requested_at: datetime
    finished_at: datetime | None


class IncidentDetailOut(IncidentOut):
    runs: list[RunOut]


class IncidentPage(BaseModel):
    items: list[IncidentOut]
    next_cursor: str | None


def build_incidents_router(incidents: IncidentReader) -> APIRouter:
    router = APIRouter(prefix="/v1/incidents", tags=["incidents"], dependencies=[READ])

    @router.get("")
    async def list_incidents(
        limit: LimitQuery = DEFAULT_LIMIT, cursor: str | None = None
    ) -> IncidentPage:
        after = decode_cursor(cursor) if cursor else None
        page = await incidents.list_recent(limit=limit, after=after)
        return IncidentPage(
            items=[IncidentOut.model_validate(incident) for incident in page.items],
            next_cursor=encode_cursor(page.next) if page.next else None,
        )

    @router.get("/{incident_id}")
    async def get_incident(incident_id: uuid.UUID) -> IncidentDetailOut:
        found = await incidents.get(incident_id)
        incident = IncidentOut.model_validate(found.incident)
        runs = [RunOut.model_validate(run) for run in found.runs]
        return IncidentDetailOut(**incident.model_dump(), runs=runs)

    return router
