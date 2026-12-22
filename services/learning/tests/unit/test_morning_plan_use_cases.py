"""The use cases behind the morning-plan activities."""

import uuid
from datetime import date

from learning_fakes import FakeTasks, clock

from learning.application.morning_plan import ListDueTasks, RescheduleOverdue
from learning.domain.planning import TaskRef

TODAY = date(2026, 12, 22)


async def test_list_due_asks_for_today_and_before() -> None:
    tasks = FakeTasks()
    tasks.due = [TaskRef(id=uuid.uuid4(), title="a", due_date=TODAY)]

    assert await ListDueTasks(tasks=tasks)(TODAY) == tasks.due
    assert tasks.due_asked == [TODAY]


async def test_reschedule_stamps_the_change_with_the_clock() -> None:
    tasks = FakeTasks()
    ids = [uuid.uuid4(), uuid.uuid4()]

    count = await RescheduleOverdue(tasks=tasks, clock=clock)(ids, to=TODAY)

    assert count == 2
    assert tasks.rescheduled == [(tuple(ids), TODAY, clock())]
