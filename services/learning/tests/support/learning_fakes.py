"""In-memory fakes of the `learning` ports, so use cases are tested without Postgres."""

import uuid
from datetime import UTC, datetime

from learning.application.paging import Keyset, Page
from learning.domain.notes import Note, NoteChanges, NoteSummary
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


class FakeNotes:
    """Records what the use cases hand to the repository."""

    def __init__(self) -> None:
        self.added: list[tuple[str, str]] = []
        self.updated: list[tuple[uuid.UUID, NoteChanges, int]] = []

    async def list_recent(self, *, limit: int, after: Keyset[datetime] | None) -> Page[NoteSummary]:
        raise NotImplementedError

    async def get(self, note_id: uuid.UUID) -> Note:
        raise NotImplementedError

    async def add(self, title: str, body: str, *, now: datetime) -> Note:
        self.added.append((title, body))
        return _note(title, body, now)

    async def update(
        self, note_id: uuid.UUID, changes: NoteChanges, *, expected_version: int, now: datetime
    ) -> Note:
        self.updated.append((note_id, changes, expected_version))
        return _note(changes.title, changes.body, now)

    async def delete(self, note_id: uuid.UUID) -> None:
        raise NotImplementedError


def _note(title: str, body: str, now: datetime) -> Note:
    return Note(
        id=uuid.UUID(int=1), title=title, body=body, version=1, created_at=now, updated_at=now
    )
