"""`list_due` and `reschedule` on Postgres: only tasks still overdue and not done move."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from learning.adapters.db.tasks import SqlTaskRepository
from learning.domain.tasks import NewTask, Task, TaskStatus

pytestmark = pytest.mark.integration

TODAY = date(2026, 12, 22)
NOW = datetime(2026, 12, 22, 0, 0, tzinfo=UTC)


async def add(
    repo: SqlTaskRepository, title: str, due: date | None, status: TaskStatus = TaskStatus.TODO
) -> Task:
    task = NewTask(title=title, description="", due_date=due, status=status)
    return await repo.add_on_top(task, now=NOW)


async def test_list_due_skips_done_later_and_undated_tasks(engine: AsyncEngine) -> None:
    repo = SqlTaskRepository(engine)
    overdue = await add(repo, "overdue", TODAY - timedelta(days=2))
    today = await add(repo, "today", TODAY, TaskStatus.DOING)
    await add(repo, "done", TODAY - timedelta(days=1), TaskStatus.DONE)
    await add(repo, "later", TODAY + timedelta(days=1))
    await add(repo, "undated", None)

    due = await repo.list_due(on_or_before=TODAY)

    assert [(ref.id, ref.due_date) for ref in due] == [
        (overdue.id, overdue.due_date),
        (today.id, TODAY),
    ]


async def test_reschedule_moves_overdue_tasks_and_bumps_their_version(
    engine: AsyncEngine,
) -> None:
    repo = SqlTaskRepository(engine)
    task = await add(repo, "overdue", TODAY - timedelta(days=1))

    count = await repo.reschedule([task.id], to=TODAY, now=NOW)

    moved = await repo.get(task.id)
    assert (count, moved.due_date, moved.version) == (1, TODAY, task.version + 1)


async def test_task_done_between_approval_and_apply_is_left_alone(engine: AsyncEngine) -> None:
    repo = SqlTaskRepository(engine)
    finished = await add(repo, "finished meanwhile", TODAY - timedelta(days=1))
    still_open = await add(repo, "still open", TODAY - timedelta(days=3))
    await repo.move(finished.id, to=TaskStatus.DONE, after_id=None, now=NOW)

    count = await repo.reschedule([finished.id, still_open.id], to=TODAY, now=NOW)

    assert count == 1
    assert (await repo.get(finished.id)).due_date == finished.due_date


async def test_task_already_moved_by_hand_is_not_counted(engine: AsyncEngine) -> None:
    repo = SqlTaskRepository(engine)
    task = await add(repo, "moved by hand", TODAY + timedelta(days=5))

    assert await repo.reschedule([task.id], to=TODAY, now=NOW) == 0
