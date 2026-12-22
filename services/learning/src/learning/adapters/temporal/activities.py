"""Activities of `learning`: thin, they call a use case. I/O happens here, never in a workflow."""

import uuid
from dataclasses import dataclass
from datetime import date

from temporalio import activity

from learning.application.morning_plan import ListDueTasks, RescheduleOverdue
from learning.domain.planning import TaskRef


@dataclass(frozen=True, slots=True, kw_only=True)
class RescheduleRequest:
    task_ids: tuple[uuid.UUID, ...]
    to: date


class MorningPlanActivities:
    def __init__(self, *, list_due: ListDueTasks, reschedule: RescheduleOverdue) -> None:
        self._list_due = list_due
        self._reschedule = reschedule

    @activity.defn(name="list_due_tasks")
    async def list_due_tasks(self, today: date) -> list[TaskRef]:
        return await self._list_due(today)

    @activity.defn(name="reschedule_tasks")
    async def reschedule_tasks(self, request: RescheduleRequest) -> int:
        return await self._reschedule(request.task_ids, to=request.to)
