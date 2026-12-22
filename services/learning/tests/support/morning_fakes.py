"""Fake activities for `MorningPlanWorkflow`, registered under the real activity names."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from temporalio import activity

from hub_common.temporal.approval import NotificationRequest
from learning.adapters.temporal.activities import RescheduleRequest
from learning.domain.planning import TaskRef


@dataclass
class FakeLearning:
    """Tasks are given as days before today: 0 is due today, 1 is overdue by a day."""

    days_late: list[int] = field(default_factory=list)
    notify_failures: int = 0
    notifications: list[NotificationRequest] = field(default_factory=list)
    notify_attempts: int = 0
    reschedules: list[RescheduleRequest] = field(default_factory=list)
    listed: list[TaskRef] = field(default_factory=list)

    def activities(self) -> list[Callable[..., Any]]:
        @activity.defn(name="list_due_tasks")
        async def list_due_tasks(today: date) -> list[TaskRef]:
            self.listed = [
                TaskRef(id=uuid.uuid4(), title=f"task {n}", due_date=today - timedelta(days=late))
                for n, late in enumerate(self.days_late)
            ]
            return self.listed

        @activity.defn(name="reschedule_tasks")
        async def reschedule_tasks(request: RescheduleRequest) -> int:
            self.reschedules.append(request)
            return len(request.task_ids)

        @activity.defn(name="send_notification")
        async def send_notification(request: NotificationRequest) -> None:
            self.notify_attempts += 1
            if self.notify_attempts <= self.notify_failures:
                message = "core is down"
                raise RuntimeError(message)
            self.notifications.append(request)

        return [list_due_tasks, reschedule_tasks, send_notification]

    def overdue_ids(self) -> tuple[uuid.UUID, ...]:
        return tuple(ref.id for ref in self.listed if ref.due_date < self.listed[-1].due_date)
