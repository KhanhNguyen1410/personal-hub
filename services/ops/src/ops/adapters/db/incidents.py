"""Incidents and their playbook runs on Postgres."""

import uuid
from datetime import datetime
from typing import Final

from sqlalchemy import RowMapping, Update, func, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from ops.adapters.db.tables import OPEN_INCIDENT_INDEX, incidents, playbook_runs
from ops.application.errors import IncidentAlreadyOpen, IncidentNotFound
from ops.application.incidents import (
    Incident,
    IncidentDetail,
    IncidentStatus,
    NewIncident,
    PlaybookRun,
    RunStatus,
)
from ops.application.paging import Keyset, Page, to_page

UNDER_WAY: Final = frozenset({IncidentStatus.AWAITING_APPROVAL, IncidentStatus.RESTARTING})


def _give_up_unanswered(incident_id: uuid.UUID) -> Update:
    """End the runs whose answer was lost: once the outcome is known, none will come.

    `finished_at` stays empty: nobody knows when the host was done.
    """
    return (
        update(playbook_runs)
        .where(
            playbook_runs.c.incident_id == incident_id,
            playbook_runs.c.status == RunStatus.RUNNING.value,
        )
        .values(status=RunStatus.FAILED.value, reason="no-answer")
    )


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

    async def open(self, incident: NewIncident) -> None:
        # Only a conflict on the id is ignored: that is this very call, made again.
        statement = (
            insert(incidents)
            .values(
                id=incident.id,
                component=incident.component,
                status=IncidentStatus.AWAITING_APPROVAL.value,
                detail=incident.detail,
                workflow_id=incident.workflow_id,
                opened_at=incident.opened_at,
            )
            .on_conflict_do_nothing(index_elements=[incidents.c.id])
        )
        try:
            async with self._engine.begin() as conn:
                await conn.execute(statement)
        except IntegrityError as err:
            if not _is_open_conflict(err):
                raise
            message = f"{incident.component} already has an open incident"
            raise IncidentAlreadyOpen(message) from err

    async def abandon(self, component: str, now: datetime) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                update(incidents)
                .where(incidents.c.component == component, incidents.c.closed_at.is_(None))
                .values(status=IncidentStatus.FAILED.value, closed_at=now)
            )

    async def record(
        self,
        incident_id: uuid.UUID,
        status: IncidentStatus,
        *,
        approval_id: uuid.UUID | None,
        closed_at: datetime | None,
    ) -> None:
        # The stored value comes first for `closed_at`: a retry must not move it.
        statement = (
            update(incidents)
            .where(incidents.c.id == incident_id)
            .values(
                status=status.value,
                approval_id=func.coalesce(approval_id, incidents.c.approval_id),
                closed_at=func.coalesce(incidents.c.closed_at, closed_at),
            )
        )
        async with self._engine.begin() as conn:
            await conn.execute(statement)
            if status not in UNDER_WAY:
                await conn.execute(_give_up_unanswered(incident_id))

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
