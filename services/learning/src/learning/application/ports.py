"""Ports of `learning`: what the use cases need from the outside world."""

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from learning.application.paging import Keyset, Page
from learning.domain.tasks import NewTask, Task, TaskChanges, TaskStatus

Clock = Callable[[], datetime]


class TaskRepository(Protocol):
    async def list_column(
        self, status: TaskStatus, *, limit: int, after: Keyset[int] | None
    ) -> Page[Task]: ...

    async def get(self, task_id: uuid.UUID) -> Task:
        """Raises TaskNotFound."""
        ...

    async def add_on_top(self, task: NewTask, *, now: datetime) -> Task: ...

    async def update(
        self, task_id: uuid.UUID, changes: TaskChanges, *, expected_version: int, now: datetime
    ) -> Task:
        """Raises TaskNotFound, VersionConflict."""
        ...

    async def move(
        self, task_id: uuid.UUID, *, to: TaskStatus, after_id: uuid.UUID | None, now: datetime
    ) -> Task:
        """Put the card in column `to`, right after `after_id` (None: at the top).

        WATCH: không tăng `version`: kéo thẻ không được làm hỏng form đang sửa ở tab khác.
        Raises TaskNotFound, AnchorNotInColumn.
        """
        ...

    async def delete(self, task_id: uuid.UUID) -> None:
        """Raises TaskNotFound."""
        ...
