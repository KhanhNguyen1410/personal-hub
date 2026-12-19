"""In-memory fakes of the `learning` ports, so use cases are tested without Postgres."""

import uuid
from datetime import UTC, datetime

from learning.application.paging import Keyset, Page
from learning.domain.tasks import NewTask, Task, TaskChanges, TaskStatus

NOW = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)


def clock() -> datetime:
    return NOW


class FakeTasks:
    """Records what the use cases hand to the repository."""

    def __init__(self) -> None:
        self.added: list[NewTask] = []
        self.updated: list[tuple[uuid.UUID, TaskChanges, int]] = []

    async def list_column(
        self, status: TaskStatus, *, limit: int, after: Keyset[int] | None
    ) -> Page[Task]:
        raise NotImplementedError

    async def get(self, task_id: uuid.UUID) -> Task:
        raise NotImplementedError

    async def add_on_top(self, task: NewTask, *, now: datetime) -> Task:
        self.added.append(task)
        return _task(task, task.status, now)

    async def update(
        self, task_id: uuid.UUID, changes: TaskChanges, *, expected_version: int, now: datetime
    ) -> Task:
        self.updated.append((task_id, changes, expected_version))
        return _task(changes, TaskStatus.TODO, now)

    async def move(
        self, task_id: uuid.UUID, *, to: TaskStatus, after_id: uuid.UUID | None, now: datetime
    ) -> Task:
        raise NotImplementedError

    async def delete(self, task_id: uuid.UUID) -> None:
        raise NotImplementedError


def _task(source: NewTask | TaskChanges, status: TaskStatus, now: datetime) -> Task:
    return Task(
        id=uuid.UUID(int=1),
        title=source.title,
        description=source.description,
        status=status,
        position=0,
        due_date=source.due_date,
        version=1,
        created_at=now,
        updated_at=now,
    )
