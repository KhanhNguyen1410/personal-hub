"""Use cases behind the morning-plan activities: read what is due, move what is overdue."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from learning.application.ports import Clock, TaskRepository
from learning.domain.planning import TaskRef


@dataclass(frozen=True, slots=True, kw_only=True)
class ListDueTasks:
    tasks: TaskRepository

    async def __call__(self, today: date) -> list[TaskRef]:
        return await self.tasks.list_due(on_or_before=today)


@dataclass(frozen=True, slots=True, kw_only=True)
class RescheduleOverdue:
    tasks: TaskRepository
    clock: Clock

    async def __call__(self, task_ids: Sequence[uuid.UUID], *, to: date) -> int:
        """How many tasks moved: those done or moved by hand since the approval stay."""
        return await self.tasks.reschedule(task_ids, to=to, now=self.clock())
