"""Incidents and their playbook runs on Postgres."""

import uuid
from datetime import datetime

from sqlalchemy import RowMapping, insert, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from ops.adapters.db.tables import OPEN_INCIDENT_INDEX, incidents, playbook_runs
from ops.application.errors import IncidentAlreadyOpen, IncidentNotFound
from ops.application.incidents import (
    Incident,
    IncidentDetail,
    IncidentStatus,
    PlaybookRun,
    RunStatus,
)
from ops.application.paging import Keyset, Page, to_page


def _is_open_conflict(error: IntegrityError) -> bool:
    # Only this index means "already open"; any other violation is a bug and must stay visible.
    cause = getattr(error.orig, "__cause__", None)
    return getattr(cause, "constraint_name", None) == OPEN_INCIDENT_INDEX


def _to_incident(row: RowMapping) -> Incident:
    return Incident(
        id=row["id"],
        component=row["component"],
        status=IncidentStatus(row["status"]),
        detail=row["detail"],
        approval_id=row["approval_id"],
        opened_at=row["opened_at"],
        closed_at=row["closed_at"],
    )


def _to_run(row: RowMapping) -> PlaybookRun:
    return PlaybookRun(
        id=row["id"],
        playbook=row["playbook"],
        service=row["service"],
        status=RunStatus(row["status"]),
        reason=row["reason"],
        requested_at=row["requested_at"],
        finished_at=row["finished_at"],
    )


class SqlIncidents:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def open(
        self, *, component: str, detail: str, workflow_id: str, now: datetime
    ) -> uuid.UUID:
        """Start an incident that waits for a decision. Raises `IncidentAlreadyOpen`."""
        incident_id = uuid.uuid4()
        statement = insert(incidents).values(
            id=incident_id,
            component=component,
            status=IncidentStatus.AWAITING_APPROVAL.value,
            detail=detail,
            workflow_id=workflow_id,
            opened_at=now,
        )
        try:
            async with self._engine.begin() as conn:
                await conn.execute(statement)
        except IntegrityError as err:
            if not _is_open_conflict(err):
                raise
            message = f"{component} already has an open incident"
            raise IncidentAlreadyOpen(message) from err
        return incident_id

    async def list_recent(self, *, limit: int, after: Keyset | None) -> Page[Incident]:
        position = tuple_(incidents.c.opened_at, incidents.c.id)
        statement = (
            select(incidents)
            .order_by(incidents.c.opened_at.desc(), incidents.c.id.desc())
            .limit(limit + 1)
        )
        if after is not None:
            statement = statement.where(position < tuple_(after.at, after.id))
        async with self._engine.connect() as conn:
            rows = [_to_incident(row) for row in (await conn.execute(statement)).mappings()]
        return to_page(rows, limit=limit, keyset=lambda i: Keyset(at=i.opened_at, id=i.id))

    async def get(self, incident_id: uuid.UUID) -> IncidentDetail:
        runs = (
            select(playbook_runs)
            .where(playbook_runs.c.incident_id == incident_id)
            .order_by(playbook_runs.c.requested_at, playbook_runs.c.id)
        )
        async with self._engine.connect() as conn:
            found = await conn.execute(select(incidents).where(incidents.c.id == incident_id))
            row = found.mappings().one_or_none()
            if row is None:
                message = f"no incident {incident_id}"
                raise IncidentNotFound(message)
            return IncidentDetail(
                incident=_to_incident(row),
                runs=tuple(_to_run(run) for run in (await conn.execute(runs)).mappings()),
            )
