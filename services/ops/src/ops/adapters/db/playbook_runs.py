"""`RunStore` on Postgres."""

import uuid
from datetime import datetime

from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import AsyncEngine

from ops.adapters.db.tables import playbook_runs
from ops.application.incidents import RunResult, RunStatus
from ops.domain.playbooks import PlaybookRequest


class SqlPlaybookRuns:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def start(
        self, run_id: uuid.UUID, incident_id: uuid.UUID, request: PlaybookRequest, now: datetime
    ) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                insert(playbook_runs).values(
                    id=run_id,
                    incident_id=incident_id,
                    playbook=request.playbook.value,
                    service=request.service.value,
                    approval_id=request.approval_id,
                    requested_at=now,
                    status=RunStatus.RUNNING.value,
                )
            )

    async def finish(self, run_id: uuid.UUID, result: RunResult, now: datetime) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                update(playbook_runs)
                .where(playbook_runs.c.id == run_id)
                .values(status=result.status.value, reason=result.reason or None, finished_at=now)
            )
