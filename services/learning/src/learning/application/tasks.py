"""Writing tasks: clean the text, then hand over to the repository."""

import uuid
from dataclasses import dataclass, replace

from learning.application.ports import Clock, TaskRepository
from learning.domain.tasks import NewTask, Task, TaskChanges
from learning.domain.text import DESCRIPTION_MAX, TITLE_MAX, clean_line, clean_markdown


def _clean_title(title: str) -> str:
    return clean_line(title, field="title", max_length=TITLE_MAX)


def _clean_description(description: str) -> str:
    return clean_markdown(description, field="description", max_length=DESCRIPTION_MAX)


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateTask:
    tasks: TaskRepository
    clock: Clock

    async def __call__(self, new: NewTask) -> Task:
        cleaned = replace(
            new, title=_clean_title(new.title), description=_clean_description(new.description)
        )
        return await self.tasks.add_on_top(cleaned, now=self.clock())


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateTask:
    tasks: TaskRepository
    clock: Clock

    async def __call__(
        self, task_id: uuid.UUID, changes: TaskChanges, *, expected_version: int
    ) -> Task:
        cleaned = replace(
            changes,
            title=_clean_title(changes.title),
            description=_clean_description(changes.description),
        )
        return await self.tasks.update(
            task_id, cleaned, expected_version=expected_version, now=self.clock()
        )
